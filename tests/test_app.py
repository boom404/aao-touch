"""The server must survive clients that vanish (Wi-Fi gone, phone asleep)."""

from __future__ import annotations

import base64
import os
import socket
import struct
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest
import uvicorn

from src.app import server_config
from src.config import load_settings


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("AAO_TOUCH_FAKE", "1")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    settings = load_settings().model_copy(update={"host": "127.0.0.1", "port": port})
    server = uvicorn.Server(server_config(settings))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.02)
    yield server, thread, port
    server.should_exit = True
    thread.join(10)


def _abort(port: int, open_websocket: bool) -> None:
    """Connect and vanish with a TCP reset instead of closing properly."""
    client = socket.create_connection(("127.0.0.1", port), timeout=5)
    if open_websocket:
        key = base64.b64encode(os.urandom(16)).decode()
        client.sendall(
            f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Key: {key}\r\n\r\n".encode()
        )
        assert client.recv(200).startswith(b"HTTP/1.1 101")
    client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
    client.close()


def test_port_stays_open_after_aborted_connections(server):
    _, _, port = server
    # Several at once: the reset has to arrive before the server accepts the connection.
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: _abort(port, open_websocket=False), range(200)))
    time.sleep(0.3)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as response:
        assert response.status == 200


def test_shutdown_does_not_hang_after_aborted_websockets(server, monkeypatch):
    # Seen in the wild with a phone, but only with unlucky timing, so provoke it: the reset
    # arrives just as the server shuts the socket down ("WinError 10054").
    def reset(self, how):
        raise ConnectionResetError(10054, "connection reset by peer")

    monkeypatch.setattr(socket.socket, "shutdown", reset)
    running, thread, port = server
    for _ in range(3):
        _abort(port, open_websocket=True)
    time.sleep(0.3)
    running.should_exit = True
    thread.join(8)
    assert not thread.is_alive()
