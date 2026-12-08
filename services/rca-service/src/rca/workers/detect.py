"""rca-detect: derives stops, incidents and anomalies from the stored plant events and writes them.

`DetectWorker` is the long-running process: it takes the writer lock, catches up on what happened
while it was down (`detect_replay`), then follows the bus. This module also holds retention and the
CLI (`run`, and `recompute` of a past range with rca-detect stopped).
"""

import argparse
import asyncio
import sys
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import structlog

from rca.core.clock import MAX_SKEW, SourceClock
from rca.core.db import create_engine
from rca.core.lock import LOCK_BUSY_MESSAGE, Lock, WriterLock, WriterLockBusy
from rca.core.models import (
    AnomalyEvent,
    BusEvent,
    BusMessage,
    HeartbeatEvent,
    IncidentEvent,
    is_raw_event,
)
from rca.core.settings import Settings
from rca.core.template import Scope, StackerTemplate, load_template
from rca.detect.pipeline import DerivedChanges, DetectPipeline
from rca.detect.stops import LATE_ALARM_REACH
from rca.ingest.bus import BusPublisher, bus_subscribe
from rca.ingest.derived import DerivedStore
from rca.ingest.derived_timescale import TimescaleDerivedStore
from rca.ingest.store import MICROSECOND, TimeSeriesStore
from rca.ingest.timescale import TimescaleStore
from rca.workers.bus_consumer import StatusCallback
from rca.workers.detect_replay import (
    STATE_LOOKBACK,
    catch_up,
    event_time,
    recompute,
    store_changes,
)
from rca.workers.runtime import (
    BUS_REOPEN_S,
    DRAIN_TIMEOUT_S,
    MAX_QUEUED_BATCHES,
    QUEUE_END,
    WRITE_TIMEOUT_S,
    BusSink,
    PublisherFactory,
    Sleep,
    Supervisor,
    log_stats_every,
    run_main,
    run_until_signalled,
    shut_down,
    write_with_retry,
)

DISMISSAL_LOOKBACK = timedelta(days=1)
GAP_RETRY_S = 5.0
FEED_CHUNK = 1000

log = structlog.get_logger()

__all__ = [
    "DetectTaskDied",
    "DetectWorker",
    "WriterLockBusy",
    "main",
    "run_retention",
    "serve",
]


class DetectTaskDied(RuntimeError):
    """A critical rca-detect task stopped with an error; the process exits so Docker restarts it."""


async def run_retention(
    store: TimeSeriesStore, derived: DerivedStore, clock: SourceClock, days: int
) -> bool:
    """Drops raw data and derived rows older than `days` of source time. In replay mode nothing is
    deleted until the clock has seen an event (before that it reads the wall clock, weeks past the
    replayed data)."""
    if clock.mode == "replay" and not clock.observed:
        return False
    cutoff = clock.now() - timedelta(days=days)
    await store.drop_raw_before(cutoff)
    deleted = await derived.purge_before(cutoff)
    log.info(
        "retention_done",
        cutoff=cutoff.isoformat(),
        stops=deleted.stops,
        incidents=deleted.incidents,
        anomalies=deleted.anomalies,
    )
    return True


class DetectWorker:
    """Takes the writer lock, catches up, then follows the bus.

    The lock check and the heartbeat start first, so losing the lock during a long catch-up is
    fatal and "Detection paused" stays accurate. The catch-up waits for the first bus connection
    (`bus_wait_s`), so nothing published between its end and the subscription is missed; raw bus
    events are buffered meanwhile (oldest dropped past `buffer_max`) and drained into the pipeline
    before the live feed continues; the pipeline drops the overlap. The bus is QoS 0: after every
    later reconnect the consumer task replays what the store holds since the last fed event (minus
    a margin) through the normal feed, before it feeds the next message. A task that dies takes
    the worker down (the process exits, Docker restarts it); a write is retried 3 times and then
    counted in `write_dropped`; so is a change dropped because the write queue is full; bus
    failures are counted and never retried.
    """

    def __init__(
        self,
        settings: Settings,
        template: StackerTemplate,
        store: TimeSeriesStore,
        derived: DerivedStore,
        lock: Lock,
        publisher_factory: PublisherFactory,
        bus_source: Callable[[StatusCallback], AsyncIterator[BusMessage]],
        clock: SourceClock,
        *,
        tick_s: float = 5.0,
        heartbeat_s: float = 30.0,
        retention_s: float = 3600.0,
        stats_interval_s: float = 60.0,
        lock_check_s: float = 30.0,
        buffer_max: int = 100_000,
        queue_max: int = MAX_QUEUED_BATCHES,
        bus_wait_s: float = 30.0,
        drain_timeout_s: float = DRAIN_TIMEOUT_S,
        write_timeout_s: float = WRITE_TIMEOUT_S,
        bus_reopen_s: float = BUS_REOPEN_S,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._template = template
        self._store = store
        self._derived = derived
        self._lock = lock
        self._bus_source = bus_source
        self._clock = clock
        self._tick_s = tick_s
        self._heartbeat_s = heartbeat_s
        self._retention_s = retention_s
        self._stats_interval_s = stats_interval_s
        self._lock_check_s = lock_check_s
        self._buffer_max = buffer_max
        self._queue_max = queue_max
        self._bus_wait_s = bus_wait_s
        self._drain_timeout_s = drain_timeout_s
        self._write_timeout_s = write_timeout_s
        self._sleep = sleep
        self._supervisor = Supervisor("detect", DetectTaskDied)
        self._sink = BusSink(publisher_factory, reopen_s=bus_reopen_s)
        self._catch_up_clock = SourceClock("replay")  # event-driven; clock takes over after it
        self._pipeline = DetectPipeline(
            template,
            self._catch_up_clock,
            settings.FRESHNESS_S,
            Scope.parse(settings.TWIN_RCA_SCOPE),
        )
        self._buffer: deque[BusEvent] = deque()
        self._live = False
        self._bus_ready = asyncio.Event()
        self._bus_connected = False
        self._catch_up_began = False
        self._gap_pending = False
        self._healing = False
        self._gap_retry_at = 0.0
        self._heal_from: datetime | None = None
        self._last_event_time: datetime | None = None
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._received = 0
        self._fed = 0
        self._caught_up = 0
        self._buffer_dropped = 0
        self._event_errors = 0
        self._written = 0
        self._write_dropped = 0
        self._dismissal_errors = 0
        self._retention_runs = 0
        self._reconnects = 0
        self._gap_catch_ups = 0
        self._gap_errors = 0

    @property
    def stats(self) -> dict[str, Any]:
        return {
            "received": self._received,
            "fed": self._fed,
            "live": self._live,
            "caught_up": self._caught_up,
            "buffer_dropped": self._buffer_dropped,
            "event_errors": self._event_errors,
            "duplicates": self._pipeline.duplicates,
            "skipped": self._pipeline.skipped,
            "written": self._written,
            "write_dropped": self._write_dropped,
            "bus_errors": self._sink.errors,
            "dismissal_errors": self._dismissal_errors,
            "retention_runs": self._retention_runs,
            "reconnects": self._reconnects,
            "gap_catch_ups": self._gap_catch_ups,
            "gap_errors": self._gap_errors,
        }

    async def run(self) -> None:
        if not await self._lock.acquire():
            raise WriterLockBusy(LOCK_BUSY_MESSAGE)
        try:
            async with self._supervisor:
                await self._run_supervised()
        finally:
            await self._lock.release()

    async def _run_supervised(self) -> None:
        spawn = self._supervisor.spawn
        writer = spawn(self._write_loop(), "detect-writer")
        others = [
            spawn(self._consume_bus(), "detect-bus"),
            spawn(self._heartbeat_loop(), "detect-heartbeat"),
            spawn(self._lock_loop(), "detect-lock"),
        ]
        stats = asyncio.create_task(
            log_stats_every(self._stats_interval_s, "detect_stats", lambda: self.stats)
        )
        try:
            await self._wait_for_bus()
            await self._catch_up()
            others += [
                spawn(self._tick_loop(), "detect-ticker"),
                spawn(self._retention_loop(), "detect-retention"),
            ]
            await asyncio.Event().wait()  # until cancelled: by a dead task or a shutdown signal
        finally:
            await shut_down(
                self._supervisor,
                helpers=[stats, *others],
                drain=[writer],
                finish=lambda: self._queue.put_nowait(QUEUE_END),
                drain_timeout_s=self._drain_timeout_s,
            )
            await self._sink.close()
            log.info("detect_stopped", **self.stats)

    def _on_status(self, connected: bool) -> None:
        self._bus_connected = connected
        if not connected:
            return
        self._bus_ready.set()
        if self._catch_up_began:  # events published while the subscription was down are lost
            self._reconnects += 1
            self._gap_pending = True
            self._mark_heal_start(self._progress())

    def _progress(self) -> datetime | None:
        """How far the pipeline has been fed: the newest event it took, or while the catch-up is
        still running, how far that has got."""
        if self._last_event_time is not None:
            return self._last_event_time
        return self._catch_up_clock.now() if self._catch_up_clock.observed else None

    def _mark_heal_start(self, at: datetime | None) -> None:
        """Keeps the earliest start of the stored events a heal must feed. It is fixed when the
        reconnect is seen: by the time the heal runs the newest event fed may be a buffered one
        from after the outage."""
        if at is not None and (self._heal_from is None or at < self._heal_from):
            self._heal_from = at

    async def _wait_for_bus(self) -> None:
        try:
            await asyncio.wait_for(self._bus_ready.wait(), self._bus_wait_s)
        except TimeoutError:
            log.warning("detect_bus_not_connected", waited_s=self._bus_wait_s)

    async def _catch_up(self) -> None:
        self._catch_up_began = True
        replayed = await catch_up(
            self._pipeline,
            self._store,
            self._derived,
            self._pipeline.stackers,
            datetime.now(UTC),
            self._write_changes,
        )
        self._caught_up = replayed.events
        self._event_errors += replayed.errors
        if self._clock.mode == "replay" and self._catch_up_clock.observed:
            self._clock.observe(self._catch_up_clock.now())
        if self._catch_up_clock.observed:
            self._last_event_time = self._catch_up_clock.now()
            if self._gap_pending:  # the connection came back while the catch-up was running
                self._mark_heal_start(self._last_event_time)
        self._pipeline.use_clock(self._clock)
        log.info("detect_caught_up", events=self._caught_up)
        # a reconnect during a heal needs another heal, still before the buffer is drained
        while self._gap_pending:
            if not await self._heal_gap():
                await asyncio.sleep(GAP_RETRY_S)
        while self._buffer:
            for _ in range(min(FEED_CHUNK, len(self._buffer))):
                self._feed(self._buffer.popleft())
            await asyncio.sleep(0)
        self._live = True  # no await since the buffer was seen empty

    async def _consume_bus(self) -> None:
        async for message in self._bus_source(self._on_status):
            if self._live and self._gap_pending:
                await self._heal_gap()
            if not is_raw_event(message):
                continue
            self._received += 1
            if self._live:
                self._feed(message)
                continue
            if len(self._buffer) >= self._buffer_max:
                self._buffer.popleft()
                self._buffer_dropped += 1
            self._buffer.append(message)
        raise RuntimeError("the bus subscription ended")

    async def _heal_gap(self) -> bool:
        """Feeds the stored events since `_heal_from` (less a margin) after a reconnect. Runs in
        the consumer task, so no live message is fed before it is done; the pipeline drops the
        overlap. Returns whether it healed; a failure is counted and retried after `GAP_RETRY_S`.

        After a reconnect during the catch-up it runs before the buffer is drained: the pipeline
        drops a point that is not newer than the last one of its tag, so the older stored events of
        the outage would be discarded as duplicates of the newer buffered ones."""
        loop_now = asyncio.get_running_loop().time()
        if loop_now < self._gap_retry_at:
            return False
        self._gap_pending = False
        now = datetime.now(UTC)
        since = (self._heal_from or now - STATE_LOOKBACK) - LATE_ALARM_REACH
        events = 0
        self._healing = True
        try:
            async for event in self._store.iter_events(
                self._pipeline.stackers, since, now + MAX_SKEW + MICROSECOND
            ):
                self._feed(event)
                events += 1
                if events % FEED_CHUNK == 0:
                    await asyncio.sleep(0)
        except Exception as exc:
            self._gap_errors += 1
            self._gap_pending = True
            self._gap_retry_at = loop_now + GAP_RETRY_S
            log.warning("detect_gap_catch_up_failed", error=repr(exc), since=since.isoformat())
            return False
        finally:
            self._healing = False
        if not self._gap_pending:  # else the connection dropped again meanwhile: keep the start
            self._heal_from = None
        self._gap_catch_ups += 1
        log.info("detect_gap_caught_up", events=events, since=since.isoformat())
        return True

    def _feed(self, event: BusEvent) -> None:
        scoped = self._pipeline.scoped_time(event)
        if scoped is not None and (self._last_event_time is None or scoped > self._last_event_time):
            self._last_event_time = scoped
        at = event_time(event)
        try:
            changes = self._pipeline.feed(event)
        except Exception as exc:
            self._event_errors += 1
            log.error(
                "detect_event_failed",
                at=None if at is None else at.isoformat(),
                error=repr(exc),
                exc_info=exc,
            )
            return
        self._fed += 1
        self._enqueue(changes)

    def _enqueue(self, changes: DerivedChanges) -> None:
        if changes.empty:
            return
        if self._queue.qsize() >= self._queue_max:
            rows = len(changes.stops) + len(changes.incidents) + len(changes.anomalies)
            self._write_dropped += rows
            log.error("write_queue_full", dropped=rows)
            return
        self._queue.put_nowait(changes)

    async def _write_loop(self) -> None:
        while (changes := await self._queue.get()) is not QUEUE_END:
            await self._write_changes(changes)

    async def _guard(self, op: Callable[[], Awaitable[Any]], what: str) -> bool:
        written = await write_with_retry(
            op, sleep=self._sleep, timeout_s=self._write_timeout_s, what=what
        )
        if not written:
            self._write_dropped += 1
        return written

    async def _write_changes(self, changes: DerivedChanges) -> None:
        stored = await store_changes(self._derived, changes, self._guard)
        self._written += len(stored.stops) + len(stored.incidents) + len(stored.anomalies)
        events: list[BusMessage] = [
            IncidentEvent(asset_path=self._template.stacker_path(i.stacker), item=i)
            for i in stored.incidents
        ]
        events += [AnomalyEvent(item=a) for a in stored.anomalies]
        if events:
            await self._sink.send(events)

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(self._tick_s)
            if self._ticks_paused:
                continue
            await self._refresh_dismissals()
            self._enqueue(self._pipeline.tick())

    @property
    def _ticks_paused(self) -> bool:
        """While the bus is down, or the events it lost are not healed yet, the pipeline's data is
        behind the source clock: a tick would flag a data gap or close an anomaly that the recompute
        of the stored events (the whole data) never sees. Also paused while the bus has never
        connected (`detect_bus_not_connected` after `bus_wait_s`): nothing live arrives then, and
        the ticker resumes with the first connection and the heal that follows it."""
        return not self._bus_connected or self._gap_pending or self._healing

    async def _refresh_dismissals(self) -> None:
        """Dismissals happen in rca-api's table: tell the builder about the recent ones, so an
        incident dismissed since it was last written stays dismissed when rca-detect updates it.
        Only incidents that started within `DISMISSAL_LOOKBACK` are asked for: the builder updates
        an incident while it runs and for about half an hour after it ended, and a stop that has
        been running for more than a day is not expected (the builder also keeps a dismissal that
        has no group for a day of source time, `ORPHAN_DISMISSAL_KEPT`). The database rule that a
        dismissal is never overwritten covers anything older."""
        now = self._clock.now()
        try:
            for stacker in self._pipeline.stackers:
                recent = await self._derived.dismissed(
                    stacker, now - DISMISSAL_LOOKBACK, now + MICROSECOND
                )
                for incident in recent:
                    self._pipeline.mark_dismissed(incident.id)
        except Exception as exc:
            self._dismissal_errors += 1
            log.warning("dismissals_refresh_failed", error=repr(exc))

    async def _heartbeat_loop(self) -> None:
        while True:
            await self._sink.send([HeartbeatEvent(sent_at=datetime.now(UTC), live=self._live)])
            await asyncio.sleep(self._heartbeat_s)

    async def _retention_loop(self) -> None:
        while True:
            try:
                if await run_retention(
                    self._store, self._derived, self._clock, self._settings.RETENTION_DAYS
                ):
                    self._retention_runs += 1
            except Exception as exc:
                log.warning("retention_failed", error=repr(exc))
            await asyncio.sleep(self._retention_s)

    async def _lock_loop(self) -> None:
        while True:
            await asyncio.sleep(self._lock_check_s)
            await self._lock.check()


async def serve(worker: DetectWorker) -> int:
    """Runs the worker until a signal; the exit code is 1 when another process holds the lock (a
    recompute, or a second rca-detect), logged without a traceback."""
    try:
        await run_until_signalled(worker.run())
    except WriterLockBusy as exc:
        log.error("detect_lock_busy", message=str(exc))
        return 1
    return 0


async def recompute_command(
    settings: Settings,
    template: StackerTemplate,
    store: TimeSeriesStore,
    derived: DerivedStore,
    lock: Lock,
    stacker: int,
    start: datetime,
    end: datetime,
) -> int:
    """The CLI half of `recompute`: prints the report and returns 0, or the lock message and 2."""
    try:
        report = await recompute(settings, template, store, derived, lock, stacker, start, end)
    except WriterLockBusy as exc:
        print(exc, file=sys.stderr)
        return 2
    print(
        f"stacker {stacker} {start.isoformat()} .. {end.isoformat()}: "
        f"stops={report.stops} short={report.short} incidents={report.incidents} "
        f"anomalies={report.anomalies} dismissals_kept={report.dismissals_kept} "
        f"dismissals_dropped={report.dismissals_dropped} event_errors={report.event_errors}"
    )
    return 0


async def _run(settings: Settings) -> int:
    template = load_template(Path(settings.TEMPLATE_PATH))
    BusPublisher(settings)  # fail fast on a bus that points at the plant broker
    engine = create_engine(settings.RCA_DATABASE_URL)
    worker = DetectWorker(
        settings,
        template,
        TimescaleStore(engine, template),
        TimescaleDerivedStore(engine),
        WriterLock(engine),
        lambda: BusPublisher(settings),
        lambda on_status: bus_subscribe(settings, on_status=on_status),
        SourceClock(settings.TWIN_SOURCE_MODE),
    )
    log.info("detect_started", mode=settings.TWIN_SOURCE_MODE, scope=settings.TWIN_RCA_SCOPE)
    try:
        return await serve(worker)
    finally:
        await engine.dispose()


async def _recompute(settings: Settings, args: argparse.Namespace) -> int:
    template = load_template(Path(settings.TEMPLATE_PATH))
    engine = create_engine(settings.RCA_DATABASE_URL)
    try:
        return await recompute_command(
            settings,
            template,
            TimescaleStore(engine, template),
            TimescaleDerivedStore(engine),
            WriterLock(engine),
            args.stacker,
            args.start,
            args.end,
        )
    finally:
        await engine.dispose()


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m rca.workers.detect")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("run", help="run the detection worker (the default)")
    again = commands.add_parser(
        "recompute", help="rebuild a stacker's stops, incidents and anomalies for a time range"
    )
    again.add_argument("--stacker", type=int, required=True)
    again.add_argument("--from", dest="start", type=_utc, required=True, metavar="ISO")
    again.add_argument("--to", dest="end", type=_utc, required=True, metavar="ISO")
    args = parser.parse_args(argv)
    if args.command == "recompute" and args.end <= args.start:
        parser.error("--to must be after --from")
    return args


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse(argv)
    if args.command == "recompute":
        run_main(lambda settings: _recompute(settings, args))
    else:
        run_main(_run)


if __name__ == "__main__":
    main()
