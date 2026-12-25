"""Held buttons: repeating, and releasing exactly once whatever happens to the tablet."""

from __future__ import annotations

import asyncio

import pytest

from src import services
from src.aao_client import FakeAAOClient
from src.models import Aircraft
from src.services import HoldTracker, WidgetService


@pytest.fixture
def held(aircraft_dict):
    button = next(w for w in aircraft_dict["pages"][0]["widgets"] if w["id"] == "btn_nostate")
    button.update(repeat_action={"event": "REPEAT"}, repeat_interval_ms=50)
    client = FakeAAOClient()
    return client, HoldTracker(client), WidgetService(Aircraft(**aircraft_dict), client)


def events(client):
    return [a.event for a in client.executed]


async def test_repeats_while_held_then_releases_last(held):
    client, holds, service = held
    assert await holds.press(service, "btn_nostate") is None
    async with asyncio.timeout(5):
        while events(client).count("REPEAT") < 2:
            await asyncio.sleep(0.01)
    await holds.release("btn_nostate")
    sent = events(client)
    assert sent[0] == "SOME_EVENT" and sent[-1] == "SOME_EVENT_OFF"
    await asyncio.sleep(0.12)
    assert events(client) == sent  # nothing repeats after the release


async def test_release_happens_only_once(held):
    client, holds, service = held
    await holds.press(service, "btn_nostate")
    await holds.release_all()
    await holds.release("btn_nostate")
    assert events(client).count("SOME_EVENT_OFF") == 1


async def test_silent_tablet_lets_go(held, monkeypatch):
    monkeypatch.setattr(services, "HOLD_TIMEOUT_S", 0.1)
    client, holds, service = held
    await holds.press(service, "btn_nostate")
    async with asyncio.timeout(5):
        while "SOME_EVENT_OFF" not in events(client):
            await asyncio.sleep(0.01)
    await holds.release_all()
    assert events(client).count("SOME_EVENT_OFF") == 1


async def test_unknown_widget_is_still_rejected(held):
    client, holds, service = held
    assert (await holds.press(service, "nope")).code == "UNKNOWN_WIDGET"
    assert client.executed == []
