"""Tracks connected WebSocket clients and broadcasts messages to them."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from starlette.websockets import WebSocket, WebSocketState

logger = logging.getLogger("src.ws")

# A client that cannot take a message within this time is dropped (it reconnects by itself).
SEND_TIMEOUT_S = 2.0


class ConnectionManager:
    """Holds the set of live WebSocket connections and fans messages out to them."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._closing: set[asyncio.Task] = set()

    @property
    def count(self) -> int:
        return len(self._clients)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
        logger.info("WebSocket connected (%d total)", len(self._clients))

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(websocket)
        logger.info("WebSocket disconnected (%d total)", len(self._clients))

    async def send_personal(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        try:
            await asyncio.wait_for(websocket.send_json(message), SEND_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 - drop any client that errors
            logger.debug("Send to client failed, removing: %r", exc)
            await self._drop(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Send a message to all clients at once, dropping any that fail or stall."""
        async with self._lock:
            targets = list(self._clients)
        await asyncio.gather(*(self.send_personal(ws, message) for ws in targets))

    async def _drop(self, websocket: WebSocket) -> None:
        """Forget a client and close its socket without waiting for it.

        Closing matters: a socket left open would still answer pings, so the tablet would
        look online while no longer receiving any values.
        """
        async with self._lock:
            if websocket not in self._clients:
                return
            self._clients.discard(websocket)
        logger.info("Dropped unresponsive WebSocket (%d left)", len(self._clients))
        task = asyncio.create_task(self._close(websocket))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    @staticmethod
    async def _close(websocket: WebSocket) -> None:
        try:
            await asyncio.wait_for(websocket.close(code=1011), SEND_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 - it is gone either way
            logger.debug("Error closing dropped client: %r", exc)

    async def close_all(self) -> None:
        """Close every connection cleanly (used on shutdown)."""
        async with self._lock:
            targets = list(self._clients)
            self._clients.clear()
        for ws in targets:
            try:
                if ws.client_state == WebSocketState.CONNECTED:
                    await ws.close()
            except Exception as exc:  # noqa: BLE001
                logger.debug("Error closing client: %s", exc)
