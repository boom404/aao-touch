"""FastAPI application: HTTP routes, the WebSocket endpoint and the app lifespan.

Run with::

    uvicorn src.main:app --host 0.0.0.0 --port 8000

Set the environment variable ``AAO_TOUCH_FAKE=1`` to run against an in-memory fake AAO
client (useful for developing the frontend without a running simulator).

The active aircraft profile is hot-reloaded: editing ``config/aircraft/<active>.json`` while
the server runs re-validates the file and pushes the new layout to every connected tablet.
A ``<active>.local.json`` next to it takes precedence, also when added or removed meanwhile.
Invalid edits are ignored (a warning is logged) so a half-saved file never crashes the server.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter, ValidationError
from starlette.websockets import WebSocketDisconnect

from . import messages
from .aao_client import AAOClient, AAOClientProtocol, FakeAAOClient
from .autoswitch import AutoSwitcher
from .config import (
    AIRCRAFT_DIR,
    ConfigError,
    list_aircraft_ids,
    load_aircraft,
    load_settings,
    profile_path,
)
from .connection_manager import ConnectionManager
from .models import (
    Aircraft,
    ClientMessage,
    PingMessage,
    PressMessage,
    ReleaseMessage,
    Settings,
)
from .polling import Poller
from .services import HoldTracker, WidgetService
from .state_manager import StateManager
from .views import public_aircraft, public_pages

logger = logging.getLogger("src")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Reject absurdly large WebSocket frames before parsing them.
MAX_WS_MESSAGE_BYTES = 8192
# How often the active profile file is checked for changes.
CONFIG_WATCH_INTERVAL_S = 1.0

_client_message_adapter = TypeAdapter(ClientMessage)


class Runtime:
    """Mutable holder for the active aircraft and its derived helpers.

    Hot-reload swaps the aircraft (and rebuilds the state manager / widget service) in
    place; the poller and WebSocket handlers always read the current objects from here.
    """

    def __init__(self, settings: Settings, client: AAOClientProtocol) -> None:
        self.settings = settings
        self.client = client
        self.aircraft: Aircraft
        self.state_manager: StateManager
        self.service: WidgetService
        self.active_page: str

    def load(self, keep_page: str | None = None) -> None:
        self.set_aircraft(load_aircraft(self.settings.active_aircraft), keep_page)

    def set_aircraft(self, aircraft: Aircraft, keep_page: str | None = None) -> None:
        self.aircraft = aircraft
        self.state_manager = StateManager(aircraft, self.settings.float_tolerance)
        self.service = WidgetService(aircraft, self.client)
        if keep_page and any(p.id == keep_page for p in aircraft.pages):
            self.active_page = keep_page
        else:
            self.active_page = aircraft.pages[0].id


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    # httpx logs one INFO line per request; with polling every ~250 ms that floods the
    # console, so keep its (and httpcore's) chatter at WARNING regardless of our level.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def _build_client(settings: Settings) -> AAOClientProtocol:
    if os.environ.get("AAO_TOUCH_FAKE") == "1":
        logger.warning("AAO_TOUCH_FAKE=1 — using in-memory fake AAO client")
        return FakeAAOClient(online=True)
    return AAOClient(settings.aao_base_url, settings.request_timeout_seconds)


async def _watch_active_profile(
    runtime: Runtime, connections: ConnectionManager, stop: asyncio.Event
) -> None:
    """Reload the active aircraft profile when its JSON file changes on disk.

    Adding or removing its ``.local.json`` replacement counts as a change too.

    The active aircraft may change underneath us (autoswitch), so the watched file is
    re-derived from the current settings each cycle and its baseline stamp re-armed when
    the active profile changes.
    """
    watched_id: str | None = None
    last_stamp: tuple[Path, float] | None = None  # file and its mtime

    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=CONFIG_WATCH_INTERVAL_S)
            break  # stop was set
        except asyncio.TimeoutError:
            pass

        active_id = runtime.settings.active_aircraft
        path = profile_path(active_id, AIRCRAFT_DIR)
        try:
            stamp = (path, path.stat().st_mtime)
        except OSError:
            stamp = None
        if active_id != watched_id:
            # Autoswitch (or first cycle) changed the active profile: re-arm the baseline
            # against the new file so we only react to *its* subsequent edits.
            watched_id = active_id
            last_stamp = stamp
            continue

        if stamp is None:
            continue
        if last_stamp is None:
            last_stamp = stamp
            continue
        if stamp == last_stamp:
            continue
        last_stamp = stamp

        try:
            runtime.load(keep_page=runtime.active_page)
        except ConfigError as exc:
            logger.warning("Live-reload skipped — invalid profile:\n%s", exc)
            if isinstance(exc.__cause__, OSError):
                last_stamp = (path, -1.0)  # file was locked, not wrong: retry on the next cycle
            continue
        except Exception:  # noqa: BLE001 - a bad profile must never end the watcher
            logger.exception("Live-reload failed")
            continue

        # Keep buttons "available" instead of flashing unavailable until the next poll.
        runtime.state_manager.aao_connected = runtime.client.healthy
        logger.info(
            "Live-reloaded '%s' (%d page(s), %d widget(s))",
            runtime.aircraft.id, len(runtime.aircraft.pages),
            sum(len(p.widgets) for p in runtime.aircraft.pages),
        )
        await connections.broadcast(
            messages.initial_state(
                runtime.aircraft,
                runtime.active_page,
                runtime.state_manager.initial_states_payload(),
                runtime.client.healthy,
            )
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    _configure_logging(settings.log_level)
    logger.info("Starting AAO-Touch on %s:%d", settings.host, settings.port)

    client = _build_client(settings)
    connections = ConnectionManager()
    runtime = Runtime(settings, client)
    runtime.load()

    poller = Poller(client, runtime, connections, settings.poll_interval_ms)
    autoswitcher = AutoSwitcher(client, runtime, connections) if settings.autoswitch else None
    stop_watch = asyncio.Event()

    app.state.settings = settings
    app.state.client = client
    app.state.connections = connections
    app.state.runtime = runtime
    app.state.poller = poller
    app.state.autoswitcher = autoswitcher

    poller.start()
    if autoswitcher is not None:
        autoswitcher.start()
    watcher = asyncio.create_task(
        _watch_active_profile(runtime, connections, stop_watch), name="config-watcher"
    )
    logger.info(
        "Active aircraft '%s' with %d page(s); awaiting AAO at %s",
        runtime.aircraft.id, len(runtime.aircraft.pages), settings.aao_base_url,
    )
    try:
        yield
    finally:
        logger.info("Shutting down AAO-Touch")
        stop_watch.set()
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher
        if autoswitcher is not None:
            await autoswitcher.stop()
        await poller.stop()
        await connections.close_all()
        await client.close()


app = FastAPI(title="AAO-Touch", version="1.0.0", lifespan=lifespan)


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------
@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


# The service worker and manifest are served from the site root (not /static) so the
# worker's scope covers the whole app — a worker at /static/sw.js could only control /static.
@app.get("/sw.js")
async def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/manifest.webmanifest")
async def manifest() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/health")
async def health() -> dict:
    client: AAOClientProtocol = app.state.client
    connections: ConnectionManager = app.state.connections
    runtime: Runtime = app.state.runtime
    return {
        "status": "ok",
        "aao_connected": client.healthy,
        "connected_clients": connections.count,
        "active_aircraft": runtime.aircraft.id,
    }


@app.get("/api/config")
async def get_config() -> dict:
    """Frontend-relevant configuration only — no internal AAO details."""
    settings: Settings = app.state.settings
    runtime: Runtime = app.state.runtime
    return {
        "active_aircraft": runtime.aircraft.id,
        "aircraft_name": runtime.aircraft.name,
        "active_page": runtime.active_page,
        "poll_interval_ms": settings.poll_interval_ms,
        "websocket_ping_interval_seconds": settings.websocket_ping_interval_seconds,
    }


@app.get("/api/aircraft")
async def list_aircraft() -> list[dict]:
    result: list[dict] = []
    for aircraft_id in list_aircraft_ids():
        try:
            ac = load_aircraft(aircraft_id)
        except ConfigError as exc:
            logger.warning("Skipping invalid aircraft '%s': %s", aircraft_id, exc)
            continue
        result.append(public_aircraft(ac))
    return result


def _load_listed_aircraft(aircraft_id: str) -> Aircraft:
    """Load a profile by client-supplied id.

    The id must be one of the files in the profile folder. Never build a path from it
    first: ``..\\``, ``C:\\`` and ``\\\\host\\share`` would all escape the folder on Windows.
    """
    if aircraft_id not in list_aircraft_ids():
        raise ConfigError(f"unknown aircraft '{aircraft_id}'")
    return load_aircraft(aircraft_id)


@app.get("/api/aircraft/{aircraft_id}")
async def get_aircraft(aircraft_id: str):
    try:
        ac = _load_listed_aircraft(aircraft_id)
    except ConfigError:
        return JSONResponse({"error": "not_found"}, status_code=404)
    data = public_aircraft(ac)
    data["pages"] = public_pages(ac)
    return data


@app.get("/api/aircraft/{aircraft_id}/pages")
async def get_aircraft_pages(aircraft_id: str):
    try:
        ac = _load_listed_aircraft(aircraft_id)
    except ConfigError:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return public_pages(ac)


# ---------------------------------------------------------------------------
# WebSocket endpoint
# ---------------------------------------------------------------------------
def _hostname(netloc: str) -> str | None:
    try:
        return urlsplit(f"//{netloc.strip()}").hostname
    except ValueError:
        return None


def _origin_allowed(websocket: WebSocket, allowed_origins: list[str]) -> bool:
    """True unless a browser opened the socket from some other website.

    Browsers do not apply the same-origin policy to WebSockets, so without this any page
    open on a device in the LAN could press buttons. Pages cannot set request headers on a
    WebSocket, which is why X-Forwarded-Host (set by a proxy) can be trusted here. Ports are
    ignored because proxies often drop them.
    """
    origin = websocket.headers.get("origin")
    if origin is None:
        return True  # not a browser
    try:
        origin_host = urlsplit(origin).hostname
    except ValueError:
        return False
    if origin_host is None:  # e.g. "null" from a sandboxed frame or a local file
        return False
    forwarded = websocket.headers.get("x-forwarded-host", "").split(",")
    own = [websocket.headers.get("host", ""), *forwarded]
    return origin_host in {_hostname(h) for h in own if h.strip()} or origin_host in allowed_origins


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    connections: ConnectionManager = app.state.connections
    runtime: Runtime = app.state.runtime

    if not _origin_allowed(websocket, runtime.settings.allowed_origins):
        logger.warning(
            "Rejected WebSocket from origin %s (own host: %s). If this is your proxy, add its "
            "host name to 'allowed_origins' in config/settings.local.json",
            websocket.headers.get("origin"), websocket.headers.get("host"),
        )
        await websocket.close(code=1008)
        return

    holds = HoldTracker(runtime.client)
    await connections.connect(websocket)
    # Send the full initial state to the freshly connected client.
    await connections.send_personal(
        websocket,
        messages.initial_state(
            runtime.aircraft,
            runtime.active_page,
            runtime.state_manager.initial_states_payload(),
            runtime.state_manager.aao_connected,
        ),
    )

    try:
        while True:
            raw = await websocket.receive_text()
            holds.touch()
            if len(raw) > MAX_WS_MESSAGE_BYTES:
                await connections.send_personal(
                    websocket, messages.error("MESSAGE_TOO_LARGE", "Message too large")
                )
                continue
            await _handle_client_message(raw, websocket, connections, runtime, holds)
    except WebSocketDisconnect:
        await connections.disconnect(websocket)
    except Exception as exc:  # noqa: BLE001 - keep the server alive on any client error
        logger.debug("WebSocket error, dropping client: %s", exc)
        await connections.disconnect(websocket)
    finally:
        # The tablet can no longer send a release for whatever it was holding.
        await holds.release_all()


async def _handle_client_message(
    raw: str,
    websocket: WebSocket,
    connections: ConnectionManager,
    runtime: Runtime,
    holds: HoldTracker,
) -> None:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        await connections.send_personal(
            websocket, messages.error("INVALID_JSON", "Message is not valid JSON")
        )
        return

    try:
        message = _client_message_adapter.validate_python(payload)
    except ValidationError:
        await connections.send_personal(
            websocket, messages.error("INVALID_MESSAGE", "Unknown or malformed message")
        )
        return

    if isinstance(message, PingMessage):
        await connections.send_personal(websocket, messages.pong())
        return

    # Resolve the service fresh each time so presses use the latest (possibly reloaded) profile.
    service: WidgetService = runtime.service
    if isinstance(message, PressMessage):
        error = await holds.press(service, message.widget_id)
    elif isinstance(message, ReleaseMessage):
        error = await holds.release(message.widget_id)
    else:  # pragma: no cover - exhaustive
        error = None

    if error is not None:
        await connections.send_personal(
            websocket, messages.error(error.code, error.message, message.widget_id)
        )


class _NoCacheStaticFiles(StaticFiles):
    """Serve static assets with revalidation so CSS/JS edits show after a normal reload."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


# Static assets (app.js, styles.css, …). Mounted last so it does not shadow routes.
app.mount("/static", _NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")
