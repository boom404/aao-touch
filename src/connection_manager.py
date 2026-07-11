"""Tracks connected WebSocket clients and broadcasts messages to them."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from starlette.websockets import WebSocket, WebSocketState

logger = logging.getLogger("src.ws")


class ConnectionManager:
    """Holds the set of live WebSocket connections and fans messages out to them."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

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
            await websocket.send_json(message)
        except Exception as exc:  # noqa: BLE001 - drop any client that errors
            logger.debug("Send to client failed, removing: %s", exc)
            await self.disconnect(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Send a message to every connected client, dropping any that fail."""
        async with self._lock:
            targets = list(self._clients)
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Broadcast to client failed, removing: %s", exc)
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._clients.discard(ws)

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
