"""Automatic aircraft-profile switching based on the loaded sim aircraft.

When ``autoswitch`` is enabled in settings, a background task periodically reads the sim's
aircraft title (``A:TITLE``) from AAO and, whenever it changes, swaps ``active_aircraft``
to whichever profile's ``match`` patterns fit. The swap reuses the same path as a live
profile reload: a fresh state manager / widget service is built and the new layout is
pushed to every connected tablet.

Each profile declares the titles it handles via a ``match`` list of case-insensitive glob
patterns (``fnmatch``), e.g. ``"*ifly*737*max 8*"``. Among matching profiles the *longest*
pattern wins, so a specific (e.g. livery-specific) pattern beats a generic family one.
"""

from __future__ import annotations

import asyncio
import logging
from fnmatch import fnmatch
from pathlib import Path
from typing import Optional

from . import messages
from .aao_client import AAOClientProtocol
from .config import AIRCRAFT_DIR, ConfigError, list_aircraft_ids, load_aircraft
from .connection_manager import ConnectionManager

logger = logging.getLogger("src.autoswitch")

# The sim aircraft title. The ", String" suffix forces a string (getstringvars) read.
TITLE_REF = "A:TITLE, String"

# How often the sim title is checked for a change.
AUTOSWITCH_INTERVAL_S = 2.0

Rule = tuple[str, list[str]]


def build_match_rules(directory: Path = AIRCRAFT_DIR) -> list[Rule]:
    """Collect ``(aircraft_id, patterns)`` for every profile that declares ``match``.

    Invalid profiles are skipped with a warning rather than aborting startup.
    """
    rules: list[Rule] = []
    for ac_id in list_aircraft_ids(directory):
        try:
            ac = load_aircraft(ac_id, directory)
        except ConfigError as exc:
            logger.warning("autoswitch: skipping invalid profile '%s': %s", ac_id, exc)
            continue
        if ac.match:
            rules.append((ac_id, ac.match))
    return rules


def _profile_stamp(directory: Path) -> dict[str, int]:
    """File name -> mtime of every profile, to notice added, edited or removed ones."""
    stamp: dict[str, int] = {}
    for path in directory.glob("*.json"):
        try:
            stamp[path.name] = path.stat().st_mtime_ns
        except OSError:  # removed in between
            continue
    return stamp


def resolve_aircraft(title: str, rules: list[Rule]) -> Optional[str]:
    """Return the best-matching aircraft id for a sim title, or None if none match.

    Matching is case-insensitive ``fnmatch``; among matches the longest pattern wins so a
    specific pattern beats a generic one.
    """
    needle = title.strip().lower()
    if not needle:
        return None
    best_id: Optional[str] = None
    best_len = -1
    for ac_id, patterns in rules:
        for pat in patterns:
            if fnmatch(needle, pat.lower()) and len(pat) > best_len:
                best_id, best_len = ac_id, len(pat)
    return best_id


class AutoSwitcher:
    """Background task that swaps the active profile to match the loaded sim aircraft."""

    def __init__(
        self,
        client: AAOClientProtocol,
        runtime: "Runtime",
        connections: ConnectionManager,
        interval_s: float = AUTOSWITCH_INTERVAL_S,
        directory: Path = AIRCRAFT_DIR,
    ) -> None:
        self._client = client
        self._runtime = runtime
        self._connections = connections
        self._interval = interval_s
        self._directory = directory
        self._stamp = _profile_stamp(directory)
        self._rules = build_match_rules(directory)
        self._last_title: Optional[str] = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    def start(self) -> None:
        if not self._rules:
            logger.warning(
                "autoswitch enabled but no aircraft profile declares 'match' patterns — "
                "staying on '%s' until one does", self._runtime.settings.active_aircraft,
            )
        if self._task is None:
            self._stop.clear()
            self._task = asyncio.create_task(self._run(), name="autoswitch")
            logger.info(
                "Autoswitch task started (%d profile(s) with match rules, interval %.0f ms)",
                len(self._rules), self._interval * 1000,
            )

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._interval)
                break  # stop was set
            except asyncio.TimeoutError:
                pass
            try:
                self._refresh_rules()
                await self._check_once()
            except Exception:  # noqa: BLE001 - never let the task die
                logger.exception("Autoswitch check failed")

    def _refresh_rules(self) -> None:
        """Re-read the match rules when a profile was added, edited or removed."""
        stamp = _profile_stamp(self._directory)
        if stamp == self._stamp:
            return
        self._stamp = stamp
        self._rules = build_match_rules(self._directory)
        self._last_title = None  # match the current title against the new rules

    async def _check_once(self) -> None:
        if not self._client.healthy:
            return
        title = await self._client.read(TITLE_REF)
        if title is None or title == "":
            return
        title = str(title)
        if title == self._last_title:
            return
        self._last_title = title

        target = resolve_aircraft(title, self._rules)
        if target is None:
            logger.info("autoswitch: no profile matches sim aircraft '%s'", title)
            return
        if target == self._runtime.settings.active_aircraft:
            return
        await self._switch(target, title)

    async def _switch(self, target: str, title: str) -> None:
        previous = self._runtime.settings.active_aircraft
        self._runtime.settings.active_aircraft = target
        try:
            self._runtime.load(keep_page=self._runtime.active_page)
        except ConfigError as exc:
            logger.warning(
                "autoswitch: failed to load '%s', staying on '%s': %s", target, previous, exc
            )
            self._runtime.settings.active_aircraft = previous
            self._last_title = None  # try again on the next check
            return

        # Keep buttons "available" instead of flashing unavailable until the next poll.
        self._runtime.state_manager.aao_connected = self._client.healthy
        logger.info("autoswitch: '%s' -> '%s' (sim aircraft '%s')", previous, target, title)
        await self._connections.broadcast(
            messages.initial_state(
                self._runtime.aircraft,
                self._runtime.active_page,
                self._runtime.state_manager.initial_states_payload(),
                self._client.healthy,
            )
        )
