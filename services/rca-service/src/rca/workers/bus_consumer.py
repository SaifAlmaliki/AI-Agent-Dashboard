import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any

import structlog

from rca.core.models import BusEvent
from rca.detect.state import StateTracker
from rca.ingest.hub import StateMessage, StreamHub, to_stream_message

TICK_S = 5.0
RESTART_DELAY_S = 1.0

log = structlog.get_logger()

StatusCallback = Callable[[bool], None]
BusSourceFactory = Callable[[StatusCallback], AsyncIterator[BusEvent]]


class BusConsumer:
    """Feeds the state tracker and the WebSocket hub from the internal bus.

    Two supervised tasks: the consumer (bus event -> tracker.apply -> hub) and the ticker
    (tracker.tick -> hub every `tick_s`). A crash in either is logged and the task restarts
    after `restart_delay_s`. `connected` is what `/v1/ready` reports as `bus`: a source that
    reports its own connection state (`reports_status`) drives it, any other source counts
    as connected while it is being iterated.
    """

    def __init__(
        self,
        source: BusSourceFactory,
        tracker: StateTracker,
        hub: StreamHub,
        *,
        reports_status: bool = False,
        tick_s: float = TICK_S,
        restart_delay_s: float = RESTART_DELAY_S,
    ) -> None:
        self._source = source
        self._tracker = tracker
        self._hub = hub
        self._reports_status = reports_status
        self._tick_s = tick_s
        self._restart_delay_s = restart_delay_s
        self._connected = False
        self._tasks: list[asyncio.Task[None]] = []

    @property
    def connected(self) -> bool:
        return self._connected

    def set_connected(self, connected: bool) -> None:
        self._connected = connected

    def start(self) -> None:
        if self._tasks:
            raise RuntimeError("BusConsumer already started")
        self._tasks = [
            asyncio.create_task(
                self._supervise("bus-consumer", self._consume), name="bus-consumer"
            ),
            asyncio.create_task(self._supervise("bus-ticker", self._tick), name="bus-ticker"),
        ]

    async def stop(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._connected = False

    async def _supervise(self, name: str, run: Callable[[], Coroutine[Any, Any, None]]) -> None:
        while True:
            try:
                await run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.error("bus_task_crashed", task=name, error=repr(exc), exc_info=exc)
            else:
                log.warning("bus_task_ended", task=name)
            await asyncio.sleep(self._restart_delay_s)

    async def _consume(self) -> None:
        events = self._source(self.set_connected)
        if not self._reports_status:
            self._connected = True
        try:
            async for event in events:
                self._handle(event)
        finally:
            self._connected = False
            aclose = getattr(events, "aclose", None)
            if aclose is not None:
                await aclose()

    def _handle(self, event: BusEvent) -> None:
        changed = self._tracker.apply(event)
        self._hub.broadcast(to_stream_message(event))
        for state in changed:
            self._hub.broadcast(StateMessage(item=state))

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(self._tick_s)
            for state in self._tracker.tick():
                self._hub.broadcast(StateMessage(item=state))
