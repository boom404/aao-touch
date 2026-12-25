"""Autoswitch: title -> profile resolution and the live profile swap."""

from __future__ import annotations

import copy
import json

import pytest

from src.aao_client import FakeAAOClient
from src.autoswitch import (
    TITLE_REF,
    AutoSwitcher,
    build_match_rules,
    resolve_aircraft,
)
from src.config import ConfigError
from src.connection_manager import ConnectionManager
from src.models import Settings

from conftest import valid_aircraft_dict, valid_settings_dict


# -- resolver ---------------------------------------------------------------
RULES = [
    ("ifly_b38m", ["*ifly*737*max*8*", "*737 max 8*", "*b38m*"]),
    ("fenix_a320", ["fnx*320*", "*fenix*a320*"]),
]


@pytest.mark.parametrize(
    "title,expected",
    [
        ("iFly 737 MAX 8 United N27261 (178 Seat)", "ifly_b38m"),
        ("Boeing 737 MAX 8 Lufthansa", "ifly_b38m"),
        ("FNX_320_LH", "fenix_a320"),
        ("Fenix A320 IAE", "fenix_a320"),
        ("Cessna 172 Skyhawk", None),
        ("", None),
        ("   ", None),
    ],
)
def test_resolve_aircraft(title, expected):
    assert resolve_aircraft(title, RULES) == expected


def test_resolve_is_case_insensitive():
    assert resolve_aircraft("IFLY 737 MAX 8", RULES) == "ifly_b38m"


def test_longest_pattern_wins_on_overlap():
    # Both match; the more specific (longer) pattern decides the winner.
    rules = [
        ("generic", ["*737*"]),
        ("specific", ["*ifly*737*max*8*"]),
    ]
    assert resolve_aircraft("iFly 737 MAX 8 UAL", rules) == "specific"


# -- rule building from disk ------------------------------------------------
def _write_profile(directory, ac_id, match):
    data = copy.deepcopy(valid_aircraft_dict())
    data["id"] = ac_id
    data["match"] = match
    (directory / f"{ac_id}.json").write_text(json.dumps(data), encoding="utf-8")


def test_build_match_rules_only_includes_profiles_with_match(tmp_path):
    directory = tmp_path / "aircraft"
    directory.mkdir()
    _write_profile(directory, "with_match", ["*foo*"])
    _write_profile(directory, "no_match", [])

    rules = build_match_rules(directory)
    ids = {ac_id for ac_id, _ in rules}
    assert ids == {"with_match"}


# -- live swap --------------------------------------------------------------
class _Runtime:
    """Minimal stand-in mirroring main.Runtime's autoswitch-relevant surface."""

    def __init__(self, settings, client, aircraft_by_id):
        self.settings = settings
        self.client = client
        self._by_id = aircraft_by_id
        self.aircraft = None
        self.state_manager = None
        self.active_page = None
        self.load()

    def load(self, keep_page=None):
        from src.state_manager import StateManager

        self.aircraft = self._by_id[self.settings.active_aircraft]
        self.state_manager = StateManager(self.aircraft, self.settings.float_tolerance)
        if keep_page and any(p.id == keep_page for p in self.aircraft.pages):
            self.active_page = keep_page
        else:
            self.active_page = self.aircraft.pages[0].id


def _aircraft(ac_id):
    from src.models import Aircraft

    data = copy.deepcopy(valid_aircraft_dict())
    data["id"] = ac_id
    return Aircraft(**data)


@pytest.mark.asyncio
async def test_switch_changes_active_aircraft_and_broadcasts():
    fenix, ifly = _aircraft("fenix_a320"), _aircraft("ifly_b38m")
    settings = Settings(**{**valid_settings_dict(), "active_aircraft": "fenix_a320"})
    client = FakeAAOClient(
        {TITLE_REF: "iFly 737 MAX 8 United N27261 (178 Seat)"}, online=True
    )
    runtime = _Runtime(settings, client, {"fenix_a320": fenix, "ifly_b38m": ifly})

    switcher = AutoSwitcher(client, runtime, ConnectionManager())
    switcher._rules = RULES  # use deterministic rules, not whatever is on disk

    await switcher._check_once()

    assert runtime.settings.active_aircraft == "ifly_b38m"
    assert runtime.aircraft is ifly


@pytest.mark.asyncio
async def test_no_switch_when_title_unchanged_or_no_match():
    fenix, ifly = _aircraft("fenix_a320"), _aircraft("ifly_b38m")
    settings = Settings(**{**valid_settings_dict(), "active_aircraft": "fenix_a320"})
    client = FakeAAOClient({TITLE_REF: "Cessna 172"}, online=True)
    runtime = _Runtime(settings, client, {"fenix_a320": fenix, "ifly_b38m": ifly})

    switcher = AutoSwitcher(client, runtime, ConnectionManager())
    switcher._rules = RULES

    await switcher._check_once()  # no profile matches a Cessna
    assert runtime.settings.active_aircraft == "fenix_a320"


@pytest.mark.asyncio
async def test_offline_client_is_skipped():
    fenix = _aircraft("fenix_a320")
    settings = Settings(**{**valid_settings_dict(), "active_aircraft": "fenix_a320"})
    client = FakeAAOClient({TITLE_REF: "iFly 737 MAX 8"}, online=False)
    runtime = _Runtime(settings, client, {"fenix_a320": fenix})

    switcher = AutoSwitcher(client, runtime, ConnectionManager())
    switcher._rules = RULES

    await switcher._check_once()
    assert runtime.settings.active_aircraft == "fenix_a320"


async def test_profile_added_while_running_is_picked_up(tmp_path):
    settings = Settings(**{**valid_settings_dict(), "active_aircraft": "old"})
    client = FakeAAOClient({TITLE_REF: "Cessna 172"})
    runtime = _Runtime(settings, client, {"old": _aircraft("old"), "c172": _aircraft("c172")})
    switcher = AutoSwitcher(client, runtime, ConnectionManager(), directory=tmp_path)
    await switcher._check_once()
    assert settings.active_aircraft == "old"

    _write_profile(tmp_path, "c172", ["cessna*"])
    switcher._refresh_rules()
    await switcher._check_once()
    assert settings.active_aircraft == "c172"


async def test_failed_switch_is_retried():
    settings = Settings(**{**valid_settings_dict(), "active_aircraft": "old"})
    client = FakeAAOClient({TITLE_REF: "Cessna 172"})
    runtime = _Runtime(settings, client, {"old": _aircraft("old"), "c172": _aircraft("c172")})
    switcher = AutoSwitcher(client, runtime, ConnectionManager())
    switcher._rules = [("c172", ["cessna*"])]

    load = runtime.load

    def broken(keep_page=None):
        raise ConfigError("locked")

    runtime.load = broken
    await switcher._check_once()
    assert settings.active_aircraft == "old"
    runtime.load = load
    await switcher._check_once()
    assert settings.active_aircraft == "c172"
