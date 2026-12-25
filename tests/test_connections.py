"""Broadcasting to several tablets, one of which may be stuck."""

from __future__ import annotations

import asyncio

from src import connection_manager
from src.connection_manager import ConnectionManager


class Socket:
    def __init__(self, stuck=False):
        self.stuck, self.sent, self.closed = stuck, [], False

    async def accept(self):
        pass

    async def send_json(self, message):
        if self.stuck:
            await asyncio.Event().wait()
        self.sent.append(message)

    async def close(self, code=1000):
        self.closed = True


async def test_stuck_client_is_dropped_and_does_not_hold_up_others(monkeypatch):
    monkeypatch.setattr(connection_manager, "SEND_TIMEOUT_S", 0.2)
    manager, stuck, good = ConnectionManager(), Socket(stuck=True), Socket()
    await manager.connect(stuck)
    await manager.connect(good)

    task = asyncio.create_task(manager.broadcast({"n": 1}))
    await asyncio.sleep(0.05)
    assert good.sent == [{"n": 1}]  # delivered while the other one is still stuck
    await task
    await asyncio.sleep(0.05)
    assert manager.count == 1
    assert stuck.closed and not good.closed
