"""Loading valid configuration and rejecting structural / grid errors."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.config import ConfigError, _expand_layouts, list_aircraft_ids, load_aircraft, load_settings
from src.models import Aircraft, Settings

from conftest import valid_aircraft_dict, valid_settings_dict


# -- loading ----------------------------------------------------------------
def test_load_valid_settings(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(valid_settings_dict()), encoding="utf-8")
    settings = load_settings(path)
    assert isinstance(settings, Settings)
    assert settings.active_aircraft == "test_ac"
    assert settings.poll_interval_ms == 250


def test_local_settings_override_only_what_they_contain(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(valid_settings_dict()), encoding="utf-8")
    (tmp_path / "settings.local.json").write_text('{"port": 9000}', encoding="utf-8")
    settings = load_settings(path)
    assert settings.port == 9000
    assert settings.active_aircraft == "test_ac"


def test_broken_local_settings_raise(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(valid_settings_dict()), encoding="utf-8")
    (tmp_path / "settings.local.json").write_text('{"prot": 9000}', encoding="utf-8")
    with pytest.raises(ConfigError, match="settings.local.json"):
        load_settings(path)


@pytest.mark.parametrize(
    "entry", ["aao.example.lan", "https://aao.example.lan", "https://AAO.example.lan:8443/"]
)
def test_allowed_origins_accept_host_or_url(entry):
    settings = Settings(**{**valid_settings_dict(), "allowed_origins": [entry]})
    assert settings.allowed_origins == ["aao.example.lan"]


def test_allowed_origins_reject_entry_without_host():
    with pytest.raises(ValidationError):
        Settings(**{**valid_settings_dict(), "allowed_origins": ["https://"]})


def test_load_valid_aircraft(tmp_path):
    directory = tmp_path / "aircraft"
    directory.mkdir()
    (directory / "test_ac.json").write_text(json.dumps(valid_aircraft_dict()), encoding="utf-8")
    aircraft = load_aircraft("test_ac", directory)
    assert isinstance(aircraft, Aircraft)
    assert len(aircraft.pages) == 1
    assert "btn_bin" in aircraft.widget_index()


def test_local_profile_replaces_the_bundled_one(tmp_path):
    bundled = valid_aircraft_dict()
    (tmp_path / "test_ac.json").write_text(json.dumps(bundled), encoding="utf-8")
    local = tmp_path / "test_ac.local.json"
    local.write_text(json.dumps({**bundled, "name": "Mine"}), encoding="utf-8")
    (tmp_path / "own.local.json").write_text(json.dumps({**bundled, "id": "own"}), encoding="utf-8")

    assert list_aircraft_ids(tmp_path) == ["own", "test_ac"]
    assert load_aircraft("test_ac", tmp_path).name == "Mine"
    assert load_aircraft("own", tmp_path).id == "own"

    local.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ConfigError, match="test_ac.local.json"):  # no silent fallback
        load_aircraft("test_ac", tmp_path)


def test_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "nope.json")


def test_invalid_json_raises(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(path)


# -- structural validation --------------------------------------------------
def test_reject_unknown_widget_type(aircraft_dict):
    aircraft_dict["pages"][0]["widgets"][0]["type"] = "blinkenlight"
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


def test_reject_duplicate_widget_ids(aircraft_dict):
    dup = copy.deepcopy(aircraft_dict["pages"][0]["widgets"][1])
    aircraft_dict["pages"][0]["widgets"].append(dup)
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


def test_reject_duplicate_page_ids(aircraft_dict):
    aircraft_dict["pages"].append(copy.deepcopy(aircraft_dict["pages"][0]))
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


def test_reject_widget_exceeding_grid(aircraft_dict):
    # col 4 + span 2 -> 5 > 4 columns
    aircraft_dict["pages"][0]["widgets"][4]["col"] = 4
    aircraft_dict["pages"][0]["widgets"][4]["col_span"] = 2
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


@pytest.mark.parametrize("field", ["row", "col", "row_span", "col_span"])
def test_reject_zero_geometry(aircraft_dict, field):
    aircraft_dict["pages"][0]["widgets"][1][field] = 0
    with pytest.raises(ValidationError):
        Aircraft(**aircraft_dict)


# -- layout array -----------------------------------------------------------
def _layout_aircraft() -> dict:
    return {
        "id": "la", "name": "LA",
        "pages": [{
            "id": "p", "label": "P", "grid": {"gap": 8},
            "layout": [
                ["a", "a", "b"],
                ["c", ".", "b"],
            ],
            "widgets": [
                {"id": "a", "type": "label", "label": "A"},
                {"id": "b", "type": "label", "label": "B"},
                {"id": "c", "type": "label", "label": "C"},
            ],
        }],
    }


def test_layout_expands_to_positions_and_grid():
    data = _layout_aircraft()
    _expand_layouts(data, Path("x"))
    ac = Aircraft(**data)
    page = ac.pages[0]
    assert (page.grid.columns, page.grid.rows, page.grid.gap) == (3, 2, 8)
    w = {x.id: x for x in page.widgets}
    assert (w["a"].row, w["a"].col, w["a"].col_span) == (1, 1, 2)   # spans two columns
    assert (w["b"].row, w["b"].col, w["b"].row_span) == (1, 3, 2)   # spans two rows
    assert (w["c"].row, w["c"].col) == (2, 1)


def test_widget_width_sizes_its_column_and_follows_it():
    # A widget's ``width`` sizes whatever column it lands in -- move it, the size follows.
    data = _layout_aircraft()
    data["pages"][0]["layout"] = [["a", "b", "c"]]
    data["pages"][0]["widgets"][1]["width"] = 0.4  # widget 'b' -> column 2
    _expand_layouts(data, Path("x"))
    ac = Aircraft(**data)
    assert ac.pages[0].grid.col_widths == [1.0, 0.4, 1.0]
    # The sugar field is consumed during expansion, not left on the widget.
    assert not hasattr(ac.pages[0].widgets[1], "width")


def test_height_sizes_row_and_no_track_sizes_when_unused():
    data = _layout_aircraft()
    data["pages"][0]["widgets"][2]["height"] = 0.5  # widget 'c' -> row 2
    _expand_layouts(data, Path("x"))
    ac = Aircraft(**data)
    assert ac.pages[0].grid.row_heights == [1.0, 0.5]
    assert ac.pages[0].grid.col_widths is None  # nobody set a width


def test_layout_non_rectangle_rejected():
    data = _layout_aircraft()
    data["pages"][0]["layout"] = [["a", "a", "b"], ["a", ".", "b"]]  # 'a' is an L-shape
    with pytest.raises(ConfigError):
        _expand_layouts(data, Path("x"))


def test_layout_unknown_id_rejected():
    data = _layout_aircraft()
    data["pages"][0]["layout"] = [["a", "z"], ["c", "b"]]  # 'z' has no widget definition
    with pytest.raises(ConfigError):
        _expand_layouts(data, Path("x"))


def test_shared_widget_pool_reused_across_pages():
    data = {
        "id": "sp", "name": "SP",
        "widgets": [
            {"id": "ias", "type": "display", "label": "IAS", "value_variable": "A:X"},
            {"id": "t", "type": "label", "label": "T"},
        ],
        "pages": [
            {"id": "p1", "label": "P1", "grid": {"gap": 4}, "layout": [["t", "t"], ["ias", "ias"]]},
            {"id": "p2", "label": "P2", "grid": {"gap": 4}, "layout": [["ias"]]},
        ],
    }
    _expand_layouts(data, Path("x"))
    ac = Aircraft(**data)
    p1 = {w.id: w for w in ac.pages[0].widgets}
    p2 = {w.id: w for w in ac.pages[1].widgets}
    # The same widget id is positioned independently on each page.
    assert (p1["ias"].row, p1["ias"].col, p1["ias"].col_span) == (2, 1, 2)
    assert (p2["ias"].row, p2["ias"].col, p2["ias"].col_span) == (1, 1, 1)


def test_shared_id_for_different_widgets_rejected():
    data = {
        "id": "sp", "name": "SP",
        "widgets": [{"id": "x", "type": "label", "label": "A"}],
        "pages": [
            {"id": "p1", "label": "P1", "grid": {"gap": 4}, "layout": [["x"]]},
            # p2 defines a *different* widget reusing id 'x' -> must be rejected
            {"id": "p2", "label": "P2", "grid": {"gap": 4}, "layout": [["x"]],
             "widgets": [{"id": "x", "type": "label", "label": "DIFFERENT"}]},
        ],
    }
    _expand_layouts(data, Path("x"))
    with pytest.raises(ValidationError):
        Aircraft(**data)
