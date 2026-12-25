"""Launcher: reads host/port from the settings and starts uvicorn.

Run from the project root with::

    python -m src.app

Do not start ``uvicorn src.main:app`` directly on Windows: it would use the event loop that
:func:`server_config` avoids.
"""

from __future__ import annotations

import sys

import uvicorn

from .config import load_settings
from .models import Settings

# Ctrl+C waits at most this long for open connections.
SHUTDOWN_TIMEOUT_S = 3


def server_config(settings: Settings) -> uvicorn.Config:
    # The default Windows loop (Proactor) cannot cope with clients that vanish, e.g. a phone
    # losing Wi-Fi: a connection aborted while being accepted closes the listening port for
    # good, and one aborted later is never counted as closed, so shutting down hangs.
    loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
    return uvicorn.Config(
        "src.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        ws_ping_interval=settings.websocket_ping_interval_seconds or None,
        loop=loop,
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_S,
    )


def main() -> None:
    server = uvicorn.Server(server_config(load_settings()))
    try:
        server.run()
    except KeyboardInterrupt:
        pass  # Ctrl+C, already handled by uvicorn
    if not server.started:
        sys.exit(3)  # e.g. port in use; start.bat keeps the window open


if __name__ == "__main__":
    main()
