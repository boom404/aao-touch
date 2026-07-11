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


def widget_state(widget_id: str, state: WidgetState) -> dict:
    return {
        "type": "widget_state",
        "widget_id": widget_id,
        "value": state.value,
        "values": state.values,
        "active": state.active,
        "available": state.available,
        "disabled": state.disabled,
        "state_index": state.state_index,
        "state_label": state.state_label,
        "state_style": state.state_style,
    }


def aao_status(connected: bool, message: str) -> dict:
    return {"type": "aao_status", "connected": connected, "message": message}


def error(code: str, message: str) -> dict:
    return {"type": "error", "code": code, "message": message}


def pong() -> dict:
    return {"type": "pong"}
