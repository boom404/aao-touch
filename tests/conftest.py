"""Shared fixtures: a valid aircraft profile and convenient builders."""

from __future__ import annotations

import copy

import pytest

from src.models import Aircraft


def valid_aircraft_dict() -> dict:
    """A small but complete aircraft profile that exercises every widget type."""
    return {
        "id": "test_ac",
        "name": "Test Aircraft",
        "pages": [
            {
                "id": "p1",
                "label": "PAGE 1",
                "grid": {"columns": 4, "rows": 4, "gap": 10},
                "widgets": [
                    {
                        "id": "title", "type": "label", "label": "TITLE",
                        "row": 1, "col": 1, "row_span": 1, "col_span": 4,
                    },
                    {
                        "id": "btn_bin", "type": "button", "label": "BIN",
                        "row": 2, "col": 1, "row_span": 1, "col_span": 1,
                        "press_action": {"rpn": "1 (>L:X)"},
                        "state": {"variable": "L:X", "active_when": 1},
                    },
                    {
                        "id": "btn_multi", "type": "button", "label": "MULTI",
                        "row": 2, "col": 2, "row_span": 1, "col_span": 1,
                        "press_action": {"rpn": "(L:M) 1 + 3 % (>L:M)"},
                        "state": {
                            "variable": "L:M",
                            "states": [
                                {"when": 0, "label": "OFF", "style": "off"},
                                {"when": 1, "label": "TAXI", "style": "warning"},
                                {"when": 2, "label": "T.O", "style": "active"},
                            ],
                        },
                    },
                    {
                        "id": "btn_nostate", "type": "button", "label": "EVT",
                        "row": 2, "col": 3, "row_span": 1, "col_span": 1,
                        "press_action": {"event": "SOME_EVENT"},
                        "release_action": {"event": "SOME_EVENT_OFF"},
                    },
                    {
                        "id": "g1", "type": "gauge", "label": "GAUGE",
                        "row": 3, "col": 1, "row_span": 1, "col_span": 2,
                        "value_variable": "A:FOO, percent",
                        "min": 0, "max": 100, "unit": "%", "decimals": 0,
                    },
                    {
                        "id": "d1", "type": "display", "label": "DISP",
                        "row": 3, "col": 3, "row_span": 1, "col_span": 2,
                        "value_variable": "A:BAR, knots", "unit": "kt", "decimals": 0,
                    },
                    {
                        "id": "sp1", "type": "spacer",
                        "row": 4, "col": 1, "row_span": 1, "col_span": 1,
                    },
                ],
            }
        ],
    }


@pytest.fixture
def aircraft_dict() -> dict:
    return copy.deepcopy(valid_aircraft_dict())


@pytest.fixture
def aircraft(aircraft_dict) -> Aircraft:
    return Aircraft(**aircraft_dict)


def valid_settings_dict() -> dict:
    return {
        "host": "0.0.0.0",
        "port": 8000,
        "aao_base_url": "http://127.0.0.1:43380/webapi",
        "poll_interval_ms": 250,
        "active_aircraft": "test_ac",
        "request_timeout_seconds": 2.0,
        "websocket_ping_interval_seconds": 20,
        "log_level": "INFO",
    }
