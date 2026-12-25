"""State computation, change detection and AAO-outage resilience."""

from __future__ import annotations

from src.aao_client import FakeAAOClient
from src.state_manager import StateManager


def _states_by_id(manager: StateManager):
    return manager.snapshot()


def test_active_from_active_when(aircraft):
    m = StateManager(aircraft)
    m.update({"L:X": 1}, connected=True)
    assert m.snapshot()["btn_bin"].active is True
    m.update({"L:X": 0}, connected=True)
    assert m.snapshot()["btn_bin"].active is False


def test_multi_state_mapping(aircraft):
    m = StateManager(aircraft)
    m.update({"L:M": 1}, connected=True)
    st = m.snapshot()["btn_multi"]
    assert st.state_index == 1
    assert st.state_label == "TAXI"
    assert st.state_style == "warning"
    assert st.active is False  # only style "active" counts as active

    m.update({"L:M": 2}, connected=True)
    st = m.snapshot()["btn_multi"]
    assert st.state_index == 2 and st.state_label == "T.O" and st.active is True


def test_binary_button_style_applied_only_when_active(aircraft_dict):
    from src.models import Aircraft
    aircraft_dict["pages"][0]["widgets"][1]["state"]["style"] = "warning"
    m = StateManager(Aircraft(**aircraft_dict))
    m.update({"L:X": 1}, connected=True)
    st = m.snapshot()["btn_bin"]
    assert st.active is True and st.state_style == "warning"
    m.update({"L:X": 0}, connected=True)
    assert m.snapshot()["btn_bin"].state_style is None


def test_display_alt_swaps_value_and_label_on_condition(aircraft_dict):
    from src.models import Aircraft
    disp = next(w for w in aircraft_dict["pages"][0]["widgets"] if w["id"] == "d1")
    disp["alt"] = {"when": "A:GND", "value_variable": "A:GS", "label": "GS"}
    m = StateManager(Aircraft(**aircraft_dict))
    refs = set(m.read_refs())
    assert {"A:GND", "A:GS"} <= refs  # condition + alt source are polled

    # in the air (GND=0): primary value, no label override
    m.update({"A:BAR, knots": 250, "A:GND": 0, "A:GS": 12}, connected=True)
    st = m.snapshot()["d1"]
    assert st.value == 250 and st.state_label is None

    # on the ground (GND=1): alternate value + label
    m.update({"A:BAR, knots": 250, "A:GND": 1, "A:GS": 12}, connected=True)
    st = m.snapshot()["d1"]
    assert st.value == 12 and st.state_label == "GS"


def test_annunciator_reads_upper_and_lower_per_lamp(aircraft_dict):
    from src.models import Aircraft
    from src.views import public_pages

    aircraft_dict["pages"][0]["widgets"].append({
        "id": "gear", "type": "annunciator", "row": 4, "col": 2,
        "lamps": [
            {"upper_variable": "L:U1", "lower_variable": "L:L1"},
            {"upper_variable": "L:U2", "lower_variable": "L:L2"},
        ],
    })
    aircraft = Aircraft(**aircraft_dict)
    m = StateManager(aircraft)

    assert {"L:U1", "L:L1", "L:U2", "L:L2"} <= set(m.read_refs())

    m.update({"L:U1": 1, "L:L1": 0, "L:U2": 0, "L:L2": 1}, connected=True)
    assert m.snapshot()["gear"].values == [1, 0, 0, 1]

    public = public_pages(aircraft)[0]["widgets"][-1]
    assert public["lamps"] == 2
    assert "L:U1" not in str(public)


def test_multiline_resolves_one_value_per_row(aircraft_dict):
    from src.models import Aircraft

    widgets = aircraft_dict["pages"][0]["widgets"]
    widgets.append({
        "id": "ml1", "type": "multiline", "row": 4, "col": 2, "label": "FLIGHT",
        "rows": [
            {"label": "IAS", "value_variable": "A:SPD"},
            {"label": "ALT", "value_variable": "A:ALT", "decimals": 0},
        ],
    })
    m = StateManager(Aircraft(**aircraft_dict))

    # Both row references are collected for polling.
    assert {"A:SPD", "A:ALT"} <= set(m.read_refs())

    m.update({"A:SPD": 250, "A:ALT": 35000}, connected=True)
    st = m.snapshot()["ml1"]
    assert st.values == [250, 35000]

    # A change in a single row is detected...
    result = m.update({"A:SPD": 250, "A:ALT": 36000}, connected=True)
    assert any(wid == "ml1" for wid, _ in result.changes)
    # ...but identical values produce no change.
    result = m.update({"A:SPD": 250, "A:ALT": 36000}, connected=True)
    assert all(wid != "ml1" for wid, _ in result.changes)


def test_button_without_state_variable_is_active_none(aircraft):
    m = StateManager(aircraft)
    m.update({}, connected=True)
    assert m.snapshot()["btn_nostate"].active is None


def test_change_detection_reports_only_changes(aircraft):
    m = StateManager(aircraft)
    first = m.update({"L:X": 1, "L:M": 0, "A:FOO, percent": 50}, connected=True)
    changed_ids = {wid for wid, _ in first.changes}
    assert {"btn_bin", "btn_multi", "g1"}.issubset(changed_ids)

    # Same values again -> no widget should be reported as changed.
    second = m.update({"L:X": 1, "L:M": 0, "A:FOO, percent": 50}, connected=True)
    assert second.changes == []
    assert second.connected_changed is False


def test_value_change_is_detected(aircraft):
    m = StateManager(aircraft)
    m.update({"A:FOO, percent": 50}, connected=True)
    result = m.update({"A:FOO, percent": 60}, connected=True)
    assert any(wid == "g1" for wid, _ in result.changes)


def test_float_tolerance_ignores_tiny_changes(aircraft):
    m = StateManager(aircraft, float_tolerance=0.01)
    m.update({"A:FOO, percent": 50.0}, connected=True)
    result = m.update({"A:FOO, percent": 50.005}, connected=True)
    assert all(wid != "g1" for wid, _ in result.changes)


def test_outage_marks_unavailable_without_crash(aircraft):
    m = StateManager(aircraft)
    m.update({"L:X": 1}, connected=True)
    result = m.update({}, connected=False)
    assert result.connected_changed is True
    snap = m.snapshot()
    assert snap["btn_bin"].available is False
    assert snap["g1"].available is False
    # Static widgets stay available.
    assert snap["title"].available is True


def test_initial_states_payload_covers_all_widgets(aircraft):
    m = StateManager(aircraft)
    m.update({"L:X": 1}, connected=True)
    payload = m.initial_states_payload()
    assert set(payload.keys()) == set(aircraft.widget_index().keys())
    assert "available" in payload["btn_bin"]


async def test_fake_client_offline_returns_nothing():
    client = FakeAAOClient({"L:X": 1}, online=True)
    assert await client.read("L:X") == 1
    client.set_online(False)
    assert await client.read_many(["L:X"]) == {}
    assert client.healthy is False


async def test_fake_client_applies_setvar_and_rpn():
    client = FakeAAOClient()
    from src.models import Action
    await client.execute(Action(set_var="NOSE", value=2))
    assert client.values["L:NOSE"] == 2
    await client.execute(Action(rpn="1 (>L:BAT)"))
    assert client.values["L:BAT"] == 1


def test_delta_message_carries_every_state_field():
    """Regression: dashed/dot/alt were in the initial snapshot but missing from deltas."""
    from src import messages
    from src.models import WidgetState

    state = WidgetState(value=78, available=True, dashed=True, dot=True, alt=True)
    msg = messages.widget_states({"fcu_spd": state})
    assert msg["states"]["fcu_spd"] == state.model_dump()
