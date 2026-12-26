"""HTTP routes, the WebSocket endpoint and the profile watcher."""

from __future__ import annotations

import asyncio
import json
import os

import pytest
import uvicorn
import websockets
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src import config, main
from src.aao_client import FakeAAOClient
from src.connection_manager import ConnectionManager
from src.models import Settings


@pytest.fixture
def http(monkeypatch):
    monkeypatch.setenv("AAO_TOUCH_FAKE", "1")
    with TestClient(main.app) as client:
        yield client


@pytest.mark.parametrize("suffix", ["", "/pages"])
@pytest.mark.parametrize(
    "aircraft_id", ["..%5Csettings", "C:%5Ctemp%5Cx", "%5C%5Chost.invalid%5Cshare%5Cx", "nope"]
)
def test_client_supplied_id_never_reaches_the_file_system(http, monkeypatch, aircraft_id, suffix):
    opened = []
    monkeypatch.setattr(main, "load_aircraft", lambda i: opened.append(i))
    assert http.get(f"/api/aircraft/{aircraft_id}{suffix}").status_code == 404
    assert opened == []


def test_listed_aircraft_is_served(http):
    listed = http.get("/api/aircraft").json()[0]["id"]
    assert http.get(f"/api/aircraft/{listed}").status_code == 200
    assert http.get(f"/api/aircraft/{listed}/pages").status_code == 200


def test_websocket_ping_and_widget_error(http):
    with http.websocket_connect("/ws") as ws:
        def receive(kind):  # skip interleaved poll deltas
            while (msg := ws.receive_json())["type"] != kind:
                pass
            return msg

        assert ws.receive_json()["type"] == "initial_state"
        ws.send_json({"type": "ping"})
        receive("pong")
        ws.send_json({"type": "press", "widget_id": "nope"})
        assert receive("error")["widget_id"] == "nope"


@pytest.mark.parametrize("failure", ["encoding", "shape", "locked"])
async def test_watcher_survives_bad_profile(tmp_path, monkeypatch, aircraft_dict, failure):
    path = tmp_path / "test_ac.json"
    mtime = 1_000_000_000

    def save(content: bytes) -> None:
        nonlocal mtime
        mtime += 10
        path.write_bytes(content)
        os.utime(path, (mtime, mtime))

    attempts = 0
    locked = False

    def load(aircraft_id):
        nonlocal attempts
        attempts += 1
        if locked:
            raise config.ConfigError("locked") from PermissionError("locked")
        return config.load_aircraft(aircraft_id, tmp_path)

    async def until(condition):
        async with asyncio.timeout(5):
            while not condition():
                await asyncio.sleep(0.005)

    monkeypatch.setattr(main, "AIRCRAFT_DIR", tmp_path)
    monkeypatch.setattr(main, "CONFIG_WATCH_INTERVAL_S", 0.01)
    monkeypatch.setattr(main, "load_aircraft", load)

    save(json.dumps(aircraft_dict).encode())
    runtime = main.Runtime(Settings(active_aircraft="test_ac"), FakeAAOClient())
    runtime.load()
    stop = asyncio.Event()
    watcher = asyncio.create_task(main._watch_active_profile(runtime, ConnectionManager(), stop))
    await asyncio.sleep(0.1)  # let it record the baseline

    aircraft_dict["name"] = "Edited"
    good = json.dumps(aircraft_dict).encode()
    locked = failure == "locked"
    save({"encoding": b'{"id": "\xfc"}', "shape": b"[]", "locked": good}[failure])
    await until(lambda: attempts >= 2)
    if failure == "locked":
        locked = False  # must be retried without another save
    else:
        save(good)
    await until(lambda: runtime.aircraft.name == "Edited")

    stop.set()
    await watcher


async def test_watcher_follows_local_profile(tmp_path, monkeypatch, aircraft_dict):
    async def until_name(name):
        async with asyncio.timeout(5):
            while runtime.aircraft.name != name:
                await asyncio.sleep(0.005)

    monkeypatch.setattr(main, "AIRCRAFT_DIR", tmp_path)
    monkeypatch.setattr(main, "CONFIG_WATCH_INTERVAL_S", 0.01)
    monkeypatch.setattr(main, "load_aircraft", lambda i: config.load_aircraft(i, tmp_path))

    bundled = aircraft_dict["name"]
    (tmp_path / "test_ac.json").write_text(json.dumps(aircraft_dict), encoding="utf-8")
    runtime = main.Runtime(Settings(active_aircraft="test_ac"), FakeAAOClient())
    runtime.load()
    stop = asyncio.Event()
    watcher = asyncio.create_task(main._watch_active_profile(runtime, ConnectionManager(), stop))
    await asyncio.sleep(0.1)  # let it record the baseline

    draft = tmp_path / "draft"
    draft.write_text(json.dumps({**aircraft_dict, "name": "Mine"}), encoding="utf-8")
    local = draft.rename(tmp_path / "test_ac.local.json")
    await until_name("Mine")
    local.unlink()
    await until_name(bundled)

    stop.set()
    await watcher


def test_malformed_layout_is_a_config_error(tmp_path):
    (tmp_path / "x.json").write_text(
        json.dumps({"id": "x", "name": "x", "pages": [{"id": "p", "label": "p", "layout": [[["a"]]]}]})
    )
    with pytest.raises(config.ConfigError):
        config.load_aircraft("x", tmp_path)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"origin": "http://testserver:8000"},
        {"origin": "https://aao.example.lan", "x-forwarded-host": "aao.example.lan"},
        {"origin": "https://listed.example.lan"},
    ],
)
def test_websocket_accepts_own_pages(http, monkeypatch, headers):
    monkeypatch.setattr(
        main.app.state.runtime.settings, "allowed_origins", ["listed.example.lan"]
    )
    with http.websocket_connect("/ws", headers=headers) as ws:
        assert ws.receive_json()["type"] == "initial_state"


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://[bad"])
def test_websocket_rejects_other_websites(http, origin):
    with pytest.raises(WebSocketDisconnect):
        with http.websocket_connect("/ws", headers={"origin": origin}):
            pass


async def test_disconnect_while_holding_runs_release_action(monkeypatch, aircraft):
    # Against a real server: the TestClient cancels the endpoint instead of closing it.
    monkeypatch.setenv("AAO_TOUCH_FAKE", "1")
    server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=0, log_config=None))
    serving = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)
        runtime = main.app.state.runtime
        runtime.set_aircraft(aircraft)
        port = server.servers[0].sockets[0].getsockname()[1]
        async with websockets.connect(f"ws://127.0.0.1:{port}/ws") as ws:
            await ws.recv()
            await ws.send(json.dumps({"type": "press", "widget_id": "btn_nostate"}))
            while not runtime.client.executed:
                await asyncio.sleep(0.01)
            ws.transport.abort()  # no close handshake, like a crashed browser
        while len(runtime.client.executed) < 2:
            await asyncio.sleep(0.01)
        assert [a.event for a in runtime.client.executed] == ["SOME_EVENT", "SOME_EVENT_OFF"]
        server.should_exit = True
        await serving
