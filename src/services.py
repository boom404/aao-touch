"""Resolving widget ids to allowed AAO actions and executing button presses.

This is the security boundary between the browser and AAO: the browser only ever sends a
``widget_id``. This module looks that id up in the *server-side* aircraft profile and,
only if it maps to a button, runs the configured action. Arbitrary script names, RPN code
or file paths from the client are impossible because nothing here trusts client strings.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

from .aao_client import AAOClientProtocol
from .models import Action, Aircraft, ButtonWidget, Widget

logger = logging.getLogger("src.services")

# A held button is let go when its tablet has been silent this long. Browsers ping every 5 s,
# so this is a lost link (Wi-Fi gone), which the socket itself would report much later.
HOLD_TIMEOUT_S = 12.0
DEFAULT_REPEAT_INTERVAL_MS = 250
MIN_REPEAT_INTERVAL_MS = 50


@dataclass
class ActionError:
    code: str
    message: str


class WidgetService:
    """Resolves widgets and performs button actions for the active aircraft."""

    def __init__(self, aircraft: Aircraft, client: AAOClientProtocol) -> None:
        self.aircraft = aircraft
        self.client = client
        self._widgets: dict[str, Widget] = aircraft.widget_index()

    def resolve(self, widget_id: str) -> Optional[Widget]:
        """Return the configured widget for ``widget_id`` or None if unknown."""
        return self._widgets.get(widget_id)

    def resolve_button(self, widget_id: str) -> tuple[Optional[ButtonWidget], Optional[ActionError]]:
        widget = self.resolve(widget_id)
        if widget is None:
            return None, ActionError("UNKNOWN_WIDGET", f"Unknown widget_id '{widget_id}'")
        if not isinstance(widget, ButtonWidget):
            return None, ActionError("NOT_A_BUTTON", f"Widget '{widget_id}' is not a button")
        return widget, None

    async def press(self, widget_id: str) -> Optional[ActionError]:
        button, error = self.resolve_button(widget_id)
        if error:
            return error
        logger.debug("press %s", widget_id)
        return await _execute(self.client, button.press_action)


async def _execute(client: AAOClientProtocol, action: Action) -> Optional[ActionError]:
    if await client.execute(action):
        return None
    return ActionError("AAO_WRITE_FAILED", "AAO did not confirm the action")


@dataclass
class _Hold:
    button: ButtonWidget
    released: asyncio.Event = field(default_factory=asyncio.Event)
    task: Optional[asyncio.Task] = None


class HoldTracker:
    """The buttons one connected tablet is currently holding down.

    Runs ``repeat_action`` while a button is held and guarantees that ``release_action``
    runs exactly once per press, also when the tablet disappears mid-press. The button is
    remembered from the press, so a profile switch in between cannot lose its release.
    """

    def __init__(self, client: AAOClientProtocol) -> None:
        self._client = client
        self._holds: dict[str, _Hold] = {}
        self._last_seen = time.monotonic()

    def touch(self) -> None:
        """Note that the tablet has just sent something."""
        self._last_seen = time.monotonic()

    async def press(self, service: WidgetService, widget_id: str) -> Optional[ActionError]:
        button, error = service.resolve_button(widget_id)
        if error:
            return error
        await self.release(widget_id)  # a second press without a release in between
        if button.release_action is None and button.repeat_action is None:
            return await service.press(widget_id)
        hold = self._holds[widget_id] = _Hold(button)
        # Held even if unconfirmed: after a timeout AAO may still have run the press.
        error = await service.press(widget_id)
        hold.task = asyncio.create_task(self._while_held(hold), name=f"hold-{widget_id}")
        return error

    async def release(self, widget_id: str) -> Optional[ActionError]:
        """End a hold. A release for something that is not held is ignored."""
        hold = self._holds.pop(widget_id, None)
        if hold is None:
            return None
        hold.released.set()
        if hold.task is not None:
            await hold.task  # let a repeat in flight finish, so the release comes last
        return await self._run_release(hold)

    async def release_all(self) -> None:
        await asyncio.gather(*(self.release(wid) for wid in list(self._holds)))

    async def _run_release(self, hold: _Hold) -> Optional[ActionError]:
        if hold.button.release_action is None:
            return None
        logger.debug("release %s", hold.button.id)
        return await _execute(self._client, hold.button.release_action)

    async def _while_held(self, hold: _Hold) -> None:
        button = hold.button
        interval = 1.0
        if button.repeat_action is not None:
            interval_ms = button.repeat_interval_ms or DEFAULT_REPEAT_INTERVAL_MS
            interval = max(interval_ms, MIN_REPEAT_INTERVAL_MS) / 1000.0
        while True:
            try:
                await asyncio.wait_for(hold.released.wait(), timeout=interval)
                return
            except asyncio.TimeoutError:
                pass
            if time.monotonic() - self._last_seen > HOLD_TIMEOUT_S:
                logger.warning("Tablet went silent while holding '%s', releasing it", button.id)
                self._holds.pop(button.id, None)
                await self._run_release(hold)
                return
            if button.repeat_action is not None:
                await self._client.execute(button.repeat_action)
