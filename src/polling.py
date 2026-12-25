"""The asynchronous polling task that reads AAO and broadcasts state changes."""

from __future__ import annotations

import asyncio
import logging

from . import messages
from .aao_client import AAOClientProtocol
from .connection_manager import ConnectionManager

logger = logging.getLogger("src.polling")


class Poller:
    """Periodically reads the required AAO variables and pushes deltas to clients.

    The state manager is read from the shared ``runtime`` on every cycle, so a live
    profile reload (which swaps in a fresh state manager) is picked up automatically.
    """

    def __init__(
        self,
        client: AAOClientProtocol,
        runtime: "Runtime",
        connections: ConnectionManager,
        interval_ms: int,
    ) -> None:
        self._client = client
        self._runtime = runtime
        self._connections = connections
        self._interval = max(interval_ms, 1) / 1000.0
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    def start(self) -> None:
        if self._task is None:
            self._stop.clear()
            self._task = asyncio.create_task(self._run(), name="aao-poller")
            logger.info("Polling task started (interval %.0f ms)", self._interval * 1000)

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
            logger.info("Polling task stopped")

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                await self._poll_once()
            except Exception:  # noqa: BLE001 - never let the loop die
                logger.exception("Polling cycle failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._interval)
            except asyncio.TimeoutError:
                pass

    async def _poll_once(self) -> None:
        state = self._runtime.state_manager
        refs = state.read_refs()
        if refs:
            values = await self._client.read_many(refs)
        else:
            await self._client.health_check()
            values = {}
        connected = self._client.healthy
        if state is not self._runtime.state_manager:
            return  # the profile was swapped while reading; these values are for the old one

        result = state.update(values, connected)

        if result.connected_changed:
            msg = "AAO connected" if connected else "AAO connection unavailable"
            logger.info(msg)
            await self._connections.broadcast(messages.aao_status(connected, msg))
            # Full refresh so every widget reflects the new connectivity.
            await self._connections.broadcast(messages.widget_states(state.snapshot()))
        elif result.changes:
            await self._connections.broadcast(messages.widget_states(dict(result.changes)))
