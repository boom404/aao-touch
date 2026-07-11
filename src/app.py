"""Convenience launcher: reads host/port from settings.json and starts uvicorn.

Equivalent to::

    uvicorn src.main:app --host 0.0.0.0 --port 8000

Run from the project root with::

    python -m src.app
"""

from __future__ import annotations

import uvicorn

from .config import load_settings


def main() -> None:
    settings = load_settings()
    uvicorn.run(
        "src.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        ws_ping_interval=settings.websocket_ping_interval_seconds or None,
    )


if __name__ == "__main__":
    main()
