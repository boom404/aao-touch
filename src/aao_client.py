"""The only module that knows how to talk to the Axis and Ohs (AAO) WebAPI.

No other module performs HTTP calls against AAO. Everything else works with widget ids
and AAO reference strings; this client turns those into the concrete WebAPI requests.

Wire format (reverse-engineered from the official AAO StreamDeck plugin, which ships its
JS source in ``…/com.lorbysi.aao.sdPlugin/``). All requests are POSTed as JSON to the base
URL (default ``http://127.0.0.1:43380/webapi``); the secondary port is always primary+1.

Reading variables — request::

    {"getvars":       [{"var": "(L:S_OH_ELEC_BAT1)", "value": 0.0}],
     "getstringvars": [{"var": "(L:Fenix-status, String)", "value": 0.0}]}

…and the response echoes the same structure with ``value`` filled in. A reference is read
as a *string* (``getstringvars``) when it contains ``", String"``, ``%!``, ``'`` or
``(STRARR``; otherwise it is numeric (``getvars``).

Writing — one of::

    {"triggers": [{"evt": "(>K:Fenix-APU_MASTER)", "value": 1.0}]}   # K: event / script id
    {"scripts":  [{"code": "1 (>L:S_OH_ELEC_BAT1)"}]}                 # S: raw RPN code
    {"setvars":  [{"var": "(>L:S_OH_EXT_LT_NOSE)", "value": 2.0}]}   # write an L:Var

Config stores the *inner* expression (no surrounding parentheses), e.g. ``L:S_OH_ELEC_BAT1``
or ``A:INDICATED ALTITUDE, feet``; this client adds the parentheses.
"""

from __future__ import annotations

import logging
from typing import Optional, Protocol, Union

import httpx

from .models import Action

logger = logging.getLogger("src.aao")

Value = Union[float, int, str, bool, None]

# A harmless variable used purely to check that the WebAPI answers.
_HEALTH_REF = "A:ZULU TIME, seconds"


def is_string_ref(ref: str) -> bool:
    """True if ``ref`` should be read as a string variable."""
    return (", String" in ref) or ("%!" in ref) or ("'" in ref) or ("(STRARR" in ref)


def wrap_read(ref: str) -> str:
    """Wrap an inner read expression in parentheses, e.g. ``L:X`` -> ``(L:X)``."""
    ref = ref.strip()
    if ref.startswith("(") and ref.endswith(")"):
        return ref
    return f"({ref})"


class AAOClientProtocol(Protocol):
    """Common surface of the real and fake AAO clients."""

    @property
    def healthy(self) -> bool: ...

    async def execute(self, action: Action) -> bool: ...

    async def read(self, ref: str) -> Value: ...

    async def read_many(self, refs: list[str]) -> dict[str, Value]: ...

    async def health_check(self) -> bool: ...

    async def close(self) -> None: ...


def action_payload(action: Action) -> dict:
    """Translate an :class:`Action` into an AAO write request body."""
    if action.rpn:
        return {"scripts": [{"code": action.rpn}]}
    if action.event:
        return {"triggers": [{"evt": f"(>K:{action.event})", "value": action.value}]}
    # set_var
    return {"setvars": [{"var": f"(>L:{action.set_var})", "value": action.value}]}


class AAOClient:
    """Async client for the AAO WebAPI backed by a reused :class:`httpx.AsyncClient`."""

    def __init__(self, base_url: str, timeout_seconds: float) -> None:
        self._base_url = base_url
        self._client = httpx.AsyncClient(timeout=timeout_seconds)
        self._healthy = False

    @property
    def healthy(self) -> bool:
        """Outcome of the latest poll (``read_many``).

        Writes and single reads run concurrently with the poll and deliberately do not
        touch this, so one failed press cannot mark the whole panel as disconnected.
        """
        return self._healthy

    def _set_healthy(self, healthy: bool) -> None:
        if healthy and not self._healthy:
            logger.info("AAO WebAPI reachable at %s", self._base_url)
        elif self._healthy and not healthy:
            logger.warning("AAO WebAPI stopped answering at %s", self._base_url)
        self._healthy = healthy

    async def _post(self, body: dict) -> Optional[dict]:
        """POST a JSON body and return the parsed JSON response, or None on failure."""
        try:
            resp = await self._client.post(
                self._base_url, json=body, headers={"Cache-Control": "no-cache"}
            )
            resp.raise_for_status()
            # The data-loop endpoint replies with JSON; writes may reply empty.
            if resp.content:
                try:
                    data = resp.json()
                except ValueError:
                    return {}
                return data if isinstance(data, dict) else {}
            return {}
        except httpx.HTTPError as exc:
            logger.debug("AAO WebAPI request failed (%s): %s", type(exc).__name__, exc)
            return None

    async def execute(self, action: Action) -> bool:
        """Perform a single write (trigger / script / setvar). Never raises.

        Returns False if AAO did not confirm it (after a timeout it may still have run).
        """
        ok = await self._post(action_payload(action)) is not None
        if not ok:
            logger.warning("AAO did not confirm action: %s", action_payload(action))
        return ok

    async def read(self, ref: str) -> Value:
        """Read a single variable. Returns None if AAO is unreachable / value unknown."""
        result = await self._fetch([ref])
        return result.get(ref) if result else None

    async def read_many(self, refs: list[str]) -> dict[str, Value]:
        """Read several variables in one request and update :attr:`healthy`.

        Duplicate refs are queried once. Returns a mapping of the original ref -> value.
        Missing/unreachable -> ref absent.
        """
        unique = list(dict.fromkeys(r for r in refs if r))
        if not unique:
            return {}
        result = await self._fetch(unique)
        self._set_healthy(result is not None)
        return result or {}

    async def _fetch(self, unique: list[str]) -> Optional[dict[str, Value]]:
        """Read distinct refs; None if AAO is unreachable."""
        getvars: list[dict] = []
        getstringvars: list[dict] = []
        wrapped_to_ref: dict[str, str] = {}
        for ref in unique:
            wrapped = wrap_read(ref)
            wrapped_to_ref[wrapped] = ref
            entry = {"var": wrapped, "value": 0.0}
            if is_string_ref(ref):
                getstringvars.append(entry)
            else:
                getvars.append(entry)

        body = {"getvars": getvars, "getstringvars": getstringvars}
        data = await self._post(body)
        if data is None:
            return None

        out: dict[str, Value] = {}
        for key in ("getvars", "getstringvars", "pulllvars", "pullstringlvars"):
            for item in data.get(key, []) or []:
                ref = wrapped_to_ref.get(item.get("var"))
                if ref is not None:
                    out[ref] = item.get("value")
        return out

    async def health_check(self) -> bool:
        """Return True if the WebAPI currently answers a trivial request."""
        await self.read_many([_HEALTH_REF])
        return self._healthy

    async def close(self) -> None:
        await self._client.aclose()


class FakeAAOClient:
    """In-memory AAO stand-in for tests and offline frontend development.

    Holds a writable variable store, applies writes (set_var / simple RPN), and can be
    switched offline to exercise the "AAO unavailable" code paths.
    """

    def __init__(self, values: Optional[dict[str, Value]] = None, *, online: bool = True) -> None:
        self.values: dict[str, Value] = dict(values or {})
        self.online = online
        self.executed: list[Action] = []

    @property
    def healthy(self) -> bool:
        return self.online

    def set_online(self, online: bool) -> None:
        self.online = online

    async def execute(self, action: Action) -> bool:
        if not self.online:
            return False
        self.executed.append(action)
        if action.set_var:
            self.values[f"L:{action.set_var}"] = action.value
        elif action.rpn:
            self._apply_rpn(action.rpn)
        return True

    def _apply_rpn(self, code: str) -> None:
        """Tiny best-effort RPN handler: supports ``<value> (>L:NAME)`` writes."""
        code = code.strip()
        if code.endswith(")") and "(>L:" in code:
            head, _, tail = code.partition("(>L:")
            name = tail[:-1].strip()
            head = head.strip()
            try:
                self.values[f"L:{name}"] = float(head)
            except ValueError:
                pass

    async def read(self, ref: str) -> Value:
        return (await self.read_many([ref])).get(ref)

    async def read_many(self, refs: list[str]) -> dict[str, Value]:
        if not self.online:
            return {}
        return {r: self.values[r] for r in dict.fromkeys(refs) if r in self.values}

    async def health_check(self) -> bool:
        return self.online

    async def close(self) -> None:  # pragma: no cover - nothing to close
        return None
