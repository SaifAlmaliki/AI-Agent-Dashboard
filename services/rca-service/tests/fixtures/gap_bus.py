"""A bus subscription the test can disconnect: events pushed while it is down are lost (QoS 0)."""

import asyncio
from collections.abc import AsyncIterator, Callable

from rca.core.models import BusMessage


class GapBus:
    def __init__(self, *, connected: bool = True) -> None:
        self._start_connected = connected
        self._queue: asyncio.Queue[BusMessage] = asyncio.Queue()
        self._on_status: Callable[[bool], None] | None = None
        self.connected = False

    def source(self, on_status: Callable[[bool], None] | None = None) -> AsyncIterator[BusMessage]:
        self._on_status = on_status
        return self._messages()

    async def _messages(self) -> AsyncIterator[BusMessage]:
        if self._start_connected:
            self.connect()
        while True:
            yield await self._queue.get()

    def connect(self) -> None:
        self.connected = True
        if self._on_status is not None:
            self._on_status(True)

    def disconnect(self) -> None:
        self.connected = False
        if self._on_status is not None:
            self._on_status(False)

    async def push(self, event: BusMessage) -> None:
        if self.connected:
            await self._queue.put(event)
