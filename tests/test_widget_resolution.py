"""Widget-id resolution and the security boundary around button actions."""

from __future__ import annotations

from src.aao_client import FakeAAOClient, action_payload, is_string_ref, wrap_read
from src.models import ButtonWidget
from src.services import HoldTracker, WidgetService


async def test_press_resolves_to_configured_action(aircraft):
    client = FakeAAOClient()
    service = WidgetService(aircraft, client)

    error = await service.press("btn_nostate")
    assert error is None
    # The action that reached AAO is exactly the one from the config, not client input.
    expected = aircraft.widget_index()["btn_nostate"].press_action
    assert client.executed == [expected]


async def test_release_runs_release_action(aircraft):
    client = FakeAAOClient()
    holds = HoldTracker(client)
    await holds.press(WidgetService(aircraft, client), "btn_nostate")
    await holds.release("btn_nostate")
    assert client.executed[-1].event == "SOME_EVENT_OFF"


async def test_release_without_release_action_is_noop(aircraft):
    client = FakeAAOClient()
    holds = HoldTracker(client)
    await holds.press(WidgetService(aircraft, client), "btn_bin")  # has no release_action
    await holds.release("btn_bin")
    assert len(client.executed) == 1


async def test_unknown_widget_id_rejected(aircraft):
    service = WidgetService(aircraft, FakeAAOClient())
    error = await service.press("does_not_exist")
    assert error is not None and error.code == "UNKNOWN_WIDGET"


async def test_non_button_widget_rejected(aircraft):
    service = WidgetService(aircraft, FakeAAOClient())
    error = await service.press("g1")  # a gauge
    assert error is not None and error.code == "NOT_A_BUTTON"


def test_resolve_only_returns_known_widgets(aircraft):
    service = WidgetService(aircraft, FakeAAOClient())
    assert isinstance(service.resolve("btn_bin"), ButtonWidget)
    assert service.resolve("'; DROP TABLE; --") is None


def test_action_payload_wire_format():
    assert action_payload(__action(event="AP_MASTER")) == {
        "triggers": [{"evt": "(>K:AP_MASTER)", "value": 1.0}]
    }
    assert action_payload(__action(rpn="1 (>L:X)")) == {"scripts": [{"code": "1 (>L:X)"}]}
    assert action_payload(__action(set_var="NOSE", value=2)) == {
        "setvars": [{"var": "(>L:NOSE)", "value": 2.0}]
    }


def test_read_ref_helpers():
    assert wrap_read("L:S_OH_ELEC_BAT1") == "(L:S_OH_ELEC_BAT1)"
    assert wrap_read("(A:FOO, percent)") == "(A:FOO, percent)"
    assert is_string_ref("L:status, String") is True
    assert is_string_ref("A:FOO, percent") is False


def __action(**kwargs):
    from src.models import Action
    return Action(**kwargs)
