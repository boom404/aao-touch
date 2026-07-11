"""Per-widget and per-action model validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models import Action, Aircraft, GaugeWidget


def test_reject_gauge_without_value_variable(aircraft_dict):
    del aircraft_dict["pages"][0]["widgets"][4]["value_variable"]
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


def test_reject_gauge_min_ge_max():
    with pytest.raises(ValidationError):
        GaugeWidget(
            id="g", type="gauge", row=1, col=1,
            value_variable="A:X, percent", min=100, max=100,
        )


def test_reject_button_without_press_action(aircraft_dict):
    del aircraft_dict["pages"][0]["widgets"][1]["press_action"]
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


def test_action_requires_exactly_one_target():
    with pytest.raises(ValidationError):
        Action()  # none set
    with pytest.raises(ValidationError):
        Action(event="A", rpn="1")  # two set
    assert Action(event="AP_MASTER").event == "AP_MASTER"
    assert Action(rpn="1 (>L:X)").rpn == "1 (>L:X)"
    assert Action(set_var="X", value=2).value == 2


def test_reject_non_positive_repeat_interval(aircraft_dict):
    aircraft_dict["pages"][0]["widgets"][1]["repeat_interval_ms"] = 0
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


def test_gauge_min_lt_max_ok():
    g = GaugeWidget(
        id="g", type="gauge", row=1, col=1,
        value_variable="A:X, percent", min=0, max=110,
    )
    assert g.max > g.min
