import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

import structlog

from rca.core.models import (
    AnomalyEvent,
    BusMessage,
    HeartbeatEvent,
    IncidentEvent,
    StackerState,
    is_raw_event,
)
from rca.detect.state import StateTracker
from rca.ingest.hub import StateMessage, StreamHub, to_stream_message

TICK_S = 5.0
RESTART_DELAY_S = 1.0
WARM_RETRY_S = 1.0
WARM_RETRY_MAX_S = 30.0

log = structlog.get_logger()

StatusCallback = Callable[[bool], None]
BusSourceFactory = Callable[[StatusCallback], AsyncIterator[BusMessage]]
WarmCallback = Callable[[], Awaitable[list[StackerState]]]


class BusConsumer:
    """Feeds the state tracker and the WebSocket hub from the internal bus.

    Two supervised tasks: the consumer (bus event -> tracker.apply -> hub) and the ticker
    (tracker.tick -> hub every `tick_s`). A crash in either is logged and the task restarts
    after `restart_delay_s`. `connected` is what `/v1/ready` reports as `bus`: a source that
    reports its own connection state (`reports_status`) drives it, any other source counts
    as connected while it is being iterated.

    Incident and anomaly events from rca-detect are forwarded to the hub; any of its messages
    except a heartbeat with `live=False` sets `detect_last_seen` (wall clock, from `wall`).

    One bad event is logged and counted (`event_errors`), never a reason to drop the
    subscription. `warm` re-seeds the tracker from the store: `request_warm()` runs it in the
    background, retrying with backoff until it succeeds (the database may still be starting),
    and a source that reports its status triggers it on every (re)subscribe, because the bus
    is QoS 0 and events are lost while it is down.
    """

    def __init__(
        self,
        source: BusSourceFactory,
        tracker: StateTracker,
        hub: StreamHub,
        *,
        warm: WarmCallback | None = None,
        reports_status: bool = False,
        tick_s: float = TICK_S,
        restart_delay_s: float = RESTART_DELAY_S,
        warm_retry_s: float | None = None,
        wall: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._source = source
        self._tracker = tracker
        self._hub = hub
        self._warm = warm
        self._reports_status = reports_status
        self._tick_s = tick_s
        self._restart_delay_s = restart_delay_s
        self._warm_retry_s = WARM_RETRY_S if warm_retry_s is None else warm_retry_s
        self._wall = wall
        self._connected = False
        self._detect_last_seen: datetime | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._warm_task: asyncio.Task[None] | None = None
        self._warm_pending = False
        self.event_errors = 0

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def detect_last_seen(self) -> datetime | None:
        """Wall-clock time of the last sign of life from rca-detect, `None` until the first."""
        return self._detect_last_seen

    def set_connected(self, connected: bool) -> None:
        was_connected, self._connected = self._connected, connected
        if connected and not was_connected:
            self.request_warm()

    def request_warm(self) -> None:
        if self._warm is None:
            return
        self._warm_pending = True
        if self._warm_task is None or self._warm_task.done():
            self._warm_task = asyncio.create_task(self._warm_loop(), name="bus-warm")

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
        warm_task, self._warm_task = self._warm_task, None
        if warm_task is not None:
            tasks.append(warm_task)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._warm_pending = False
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

    async def _warm_loop(self) -> None:
        assert self._warm is not None
        while self._warm_pending:
            self._warm_pending = False
            delay = self._warm_retry_s
            while True:
                try:
                    changed = await self._warm()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    log.error("warm_failed", error=repr(exc), retry_in_s=delay)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, WARM_RETRY_MAX_S)
                else:
                    break
            for state in changed:
                self._hub.broadcast(StateMessage(item=state))

    async def _consume(self) -> None:
        events = self._source(self.set_connected)
        if not self._reports_status:
            self._connected = True
        try:
            async for event in events:
                try:
                    self._handle(event)
                except Exception as exc:
                    self.event_errors += 1
                    log.error("bus_event_failed", error=repr(exc), exc_info=exc)
        finally:
            self._connected = False
            aclose = getattr(events, "aclose", None)
            if aclose is not None:
                await aclose()

    def _handle(self, event: BusMessage) -> None:
        if not is_raw_event(event):
            self._handle_derived(event)
            return
        changed = self._tracker.apply(event)
        self._hub.broadcast(to_stream_message(event))
        for state in changed:
            self._hub.broadcast(StateMessage(item=state))

    def _handle_derived(self, event: IncidentEvent | AnomalyEvent | HeartbeatEvent) -> None:
        """What rca-detect sends: a sign of life (not from a heartbeat that says it is still
        catching up) and, for incidents and anomalies, a message for the clients."""
        if not (isinstance(event, HeartbeatEvent) and not event.live):
            self._detect_last_seen = self._wall()
        if not isinstance(event, HeartbeatEvent):
            self._hub.broadcast(to_stream_message(event))

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(self._tick_s)
            for state in self._tracker.tick():
                self._hub.broadcast(StateMessage(item=state))
