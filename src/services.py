"""Resolving widget ids to allowed AAO actions and executing button presses.

This is the security boundary between the browser and AAO: the browser only ever sends a
``widget_id``. This module looks that id up in the *server-side* aircraft profile and,
only if it maps to a button, runs the configured action. Arbitrary script names, RPN code
or file paths from the client are impossible because nothing here trusts client strings.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from .aao_client import AAOClientProtocol
from .models import Aircraft, ButtonWidget, Widget

logger = logging.getLogger("src.services")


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

    def _resolve_button(self, widget_id: str) -> tuple[Optional[ButtonWidget], Optional[ActionError]]:
        widget = self.resolve(widget_id)
        if widget is None:
            return None, ActionError("UNKNOWN_WIDGET", f"Unknown widget_id '{widget_id}'")
        if not isinstance(widget, ButtonWidget):
            return None, ActionError("NOT_A_BUTTON", f"Widget '{widget_id}' is not a button")
        return widget, None

    async def press(self, widget_id: str) -> Optional[ActionError]:
        button, error = self._resolve_button(widget_id)
        if error:
            return error
        logger.debug("press %s", widget_id)
        await self.client.execute(button.press_action)
        return None

    async def release(self, widget_id: str) -> Optional[ActionError]:
        button, error = self._resolve_button(widget_id)
        if error:
            return error
        if button.release_action is not None:
            logger.debug("release %s", widget_id)
            await self.client.execute(button.release_action)
        return None
