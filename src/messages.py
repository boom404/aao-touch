"""Builders for outbound WebSocket messages (server -> browser).

Keeping these in one place guarantees every code path emits the exact same schema.
"""

from __future__ import annotations

from .models import Aircraft, WidgetState
from .views import public_aircraft, public_pages


def initial_state(
    aircraft: Aircraft,
    active_page: str,
    states: dict[str, dict],
    aao_connected: bool,
) -> dict:
    return {
        "type": "initial_state",
        "aircraft": public_aircraft(aircraft),
        "pages": public_pages(aircraft),
        "active_page": active_page,
        "states": states,
        "aao_connected": aao_connected,
    }


def widget_states(states: dict[str, WidgetState]) -> dict:
    """All widgets that changed in one poll, in the same shape as ``initial_state``."""
    return {"type": "widget_states", "states": {w: s.model_dump() for w, s in states.items()}}


def aao_status(connected: bool, message: str) -> dict:
    return {"type": "aao_status", "connected": connected, "message": message}


def error(code: str, message: str, widget_id: str | None = None) -> dict:
    """``widget_id`` is set when the error belongs to a press/release of that widget."""
    return {"type": "error", "code": code, "message": message, "widget_id": widget_id}


def pong() -> dict:
    return {"type": "pong"}
