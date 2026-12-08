"""rca-detect: derives stops, incidents and anomalies from the stored plant events and writes them.

`DetectWorker` is the long-running process: it takes the writer lock, catches up on what happened
while it was down, then follows the bus. `recompute` rebuilds a past range from the stored events
(rca-detect stopped). Both feed a `DetectPipeline`; replaying stored events runs it on an
event-driven clock and ticks it every 5 s of event time, exactly as the live ticker does, so
replayed results match what operators saw.
"""

import argparse
import asyncio
import sys
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import structlog

from rca.core.clock import SourceClock
from rca.core.db import create_engine
from rca.core.lock import Lock, WriterLock, WriterLockBusy
from rca.core.models import (
    Anomaly,
    AnomalyEvent,
    BusEvent,
    BusMessage,
    HeartbeatEvent,
    Incident,
    IncidentEvent,
    Stop,
    TagBatch,
    is_raw_event,
)
from rca.core.settings import Settings
from rca.core.template import Scope, StackerTemplate, load_template
from rca.detect.pipeline import DerivedChanges, DetectPipeline
from rca.ingest.bus import BusPublisher, bus_subscribe
from rca.ingest.derived import DerivedStore
from rca.ingest.derived_timescale import TimescaleDerivedStore
from rca.ingest.store import TimeSeriesStore
from rca.ingest.timescale import TimescaleStore
from rca.workers.runtime import (
    BUS_REOPEN_S,
    BusSink,
    PublisherFactory,
    Sleep,
    Supervisor,
    log_stats_every,
    run_main,
    run_until_signalled,
    write_with_retry,
)

PRE_ROLL = timedelta(minutes=30)
EMIT_LEAD = timedelta(minutes=10)
STATE_LOOKBACK = timedelta(hours=1)
REPLAY_TICK = timedelta(seconds=5)
DISMISSAL_LOOKBACK = timedelta(days=1)
STORED_STOPS_LIMIT = 100_000
FEED_CHUNK = 1000
DRAIN_TIMEOUT_S = 10.0
WRITE_TIMEOUT_S = 10.0
LOCK_BUSY_MESSAGE = "stop rca-detect first (docker compose stop rca-detect)"
_MICROSECOND = timedelta(microseconds=1)
_END = object()

log = structlog.get_logger()

WriteChanges = Callable[[DerivedChanges], Awaitable[Any]]
Guard = Callable[[Callable[[], Awaitable[Any]], str], Awaitable[bool]]
Seeds = list[tuple[Incident, list[Stop]]]

__all__ = [
    "DetectTaskDied",
    "DetectWorker",
    "RecomputeReport",
    "WriterLockBusy",
    "catch_up",
    "main",
    "recompute",
    "run_retention",
    "store_changes",
]


class DetectTaskDied(RuntimeError):
    """A critical rca-detect task stopped with an error; the process exits so Docker restarts it."""


@dataclass(frozen=True)
class RecomputeReport:
    stops: int
    short: int
    incidents: int
    anomalies: int
    dismissals_kept: int
    dismissals_dropped: int


async def _direct(op: Callable[[], Awaitable[Any]], _what: str) -> bool:
    await op()
    return True


async def store_changes(
    derived: DerivedStore, changes: DerivedChanges, guard: Guard = _direct
) -> DerivedChanges:
    """Upserts stops, then incidents, then anomalies. `guard` runs each upsert (the worker's retries
    it) and says whether it went through. Returns what was stored, incidents as the store returned
    them."""
    stops = [s for s in changes.stops if await guard(lambda s=s: derived.upsert_stop(s), "stop")]
    incidents: list[Incident] = []
    for incident in changes.incidents:
        stored: list[Incident] = []

        async def put(incident: Incident = incident, stored: list[Incident] = stored) -> None:
            stored.append(await derived.upsert_incident(incident))

        if await guard(put, "incident"):
            incidents.append(stored[-1])
    anomalies = [
        a
        for a in changes.anomalies
        if await guard(lambda a=a: derived.upsert_anomaly(a), "anomaly")
    ]
    return DerivedChanges(tuple(stops), tuple(incidents), tuple(anomalies))


def _event_time(event: BusEvent) -> datetime | None:
    if isinstance(event, TagBatch):
        return max((p.timestamp for p in event.items), default=None)
    return event.timestamp


async def _replay(
    pipeline: DetectPipeline,
    events: AsyncIterator[BusEvent],
    write: WriteChanges,
    *,
    until: datetime | None = None,
) -> int:
    """Feeds stored events in order and ticks the pipeline every 5 s of event time (before the
    event that crosses the tick), up to `until` once the events run out."""
    clock = pipeline.clock
    if clock.mode != "replay":
        raise ValueError("replaying stored events needs an event-driven (replay-mode) clock")
    next_tick: datetime | None = None
    count = 0

    async def emit(changes: DerivedChanges) -> None:
        if not changes.empty:
            await write(changes)

    async def tick_to(limit: datetime) -> None:
        nonlocal next_tick
        while next_tick is not None and next_tick <= limit:
            clock.observe(next_tick)
            await emit(pipeline.tick())
            next_tick += REPLAY_TICK

    async for event in events:
        at = _event_time(event)
        if at is not None:
            if next_tick is None:
                next_tick = at + REPLAY_TICK
            await tick_to(at)
        await emit(pipeline.feed(event))
        count += 1
    if until is not None:
        await tick_to(until)
    return count


async def _load_seeds(
    derived: DerivedStore,
    stacker: int,
    replay_start: datetime,
    emit_from: datetime,
    upto: datetime,
    *,
    keep_stops_before: datetime | None = None,
) -> Seeds:
    """The stored incidents (with their stored stops) the replay must know about: every dismissed
    one in range, and the non-dismissed ones that started before `emit_from` and that the replayed
    stops may extend: the stacker's latest, and any that a stored stop in range belongs to. Later
    ones are re-derived, and seeding them would let them absorb earlier stops. With
    `keep_stops_before`, a non-dismissed incident keeps only the stops that started before it (the
    rest are about to be deleted and re-derived)."""
    found: dict[UUID, Incident] = {}
    latest = await derived.latest_incident(stacker, emit_from)
    if latest is not None:
        found[latest.id] = latest
    for stop in await derived.stops(stacker, replay_start, upto, True, STORED_STOPS_LIMIT):
        if stop.incident_id is None or stop.incident_id in found:
            continue
        incident = await derived.get_incident(stop.incident_id)
        if incident is not None and (
            incident.status == "dismissed" or incident.started_at < emit_from
        ):
            found[incident.id] = incident
    for incident in await derived.dismissed(stacker, replay_start, upto):
        found[incident.id] = incident
    seeds: Seeds = []
    for incident in sorted(found.values(), key=lambda i: i.started_at):
        stops = await derived.stops_for_incident(incident.id)
        if keep_stops_before is not None and incident.status != "dismissed":
            stops = [s for s in stops if s.started_at < keep_stops_before]
        seeds.append((incident, stops))
    return seeds


def _apply_seeds(
    pipeline: DetectPipeline, seeds: Seeds, *, rewrite_dismissed: bool = False
) -> None:
    for incident, stops in seeds:
        dismissed = incident.status == "dismissed"
        if stops:
            pipeline.seed(incident, stops, rewrite=rewrite_dismissed and dismissed)
        elif dismissed:
            pipeline.seed_dismissed([incident])


async def _emit_start(
    store: TimeSeriesStore, derived: DerivedStore, stacker: int
) -> datetime | None:
    latest_stop = await derived.latest_stop_start(stacker)
    if latest_stop is None:
        last_seen = (await store.latest_state_inputs(stacker)).last_seen
        if last_seen is None:
            return None
        latest_stop = last_seen - STATE_LOOKBACK
    return latest_stop - EMIT_LEAD


async def catch_up(
    pipeline: DetectPipeline,
    store: TimeSeriesStore,
    derived: DerivedStore,
    stackers: list[int],
    now: datetime,
    write: WriteChanges,
) -> int:
    """Replays what the stored events say happened since each stacker's latest stored stop (10 min
    before it; an hour before its last event when it has none) and `write`s every change. Returns
    the number of events replayed. The pipeline needs an event-driven clock; its emit window is
    reopened afterwards."""
    starts: dict[int, datetime] = {}
    for stacker in stackers:
        start = await _emit_start(store, derived, stacker)
        if start is not None:
            starts[stacker] = start
    if not starts:
        return 0
    replay_start = min(starts.values()) - PRE_ROLL
    upto = now + _MICROSECOND
    for stacker, emit_from in starts.items():
        _apply_seeds(pipeline, await _load_seeds(derived, stacker, replay_start, emit_from, upto))
    pipeline.set_emit_window(starts)
    try:
        events = store.iter_events(list(starts), replay_start, upto)
        return await _replay(pipeline, events, write)
    finally:
        pipeline.set_emit_window()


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


@dataclass
class _Rebuilt:
    stops: dict[UUID, Stop] = field(default_factory=dict)
    incidents: dict[UUID, Incident] = field(default_factory=dict)
    anomalies: dict[UUID, Anomaly] = field(default_factory=dict)

    def add(self, stored: DerivedChanges) -> None:
        self.stops |= {s.id: s for s in stored.stops}
        self.incidents |= {i.id: i for i in stored.incidents}
        self.anomalies |= {a.id: a for a in stored.anomalies}


async def recompute(
    settings: Settings,
    template: StackerTemplate,
    store: TimeSeriesStore,
    derived: DerivedStore,
    lock: Lock,
    stacker: int,
    start: datetime,
    end: datetime,
) -> RecomputeReport:
    """Deletes the stacker's derived rows that started in [start, end) and rebuilds them from the
    stored events. Dismissed incidents are seeded with their stored stops (read before the delete),
    so they come back with the same id, dismissal and stops; one the new run no longer produces is
    dropped. Nothing is published on the bus."""
    if not await lock.acquire():
        raise WriterLockBusy(LOCK_BUSY_MESSAGE)
    try:
        replay_start = start - PRE_ROLL
        dismissed = await derived.dismissed(stacker, start, end)
        seeds = await _load_seeds(
            derived, stacker, replay_start, start, end, keep_stops_before=start
        )
        await derived.delete_derived(stacker, start, end)
        pipeline = DetectPipeline(
            template,
            SourceClock("replay"),
            settings.FRESHNESS_S,
            Scope.parse(f"stacking:{stacker}"),
            emit_from={stacker: start},
            emit_until=end,
        )
        _apply_seeds(pipeline, seeds, rewrite_dismissed=True)
        rebuilt = _Rebuilt()

        async def write(changes: DerivedChanges) -> None:
            rebuilt.add(await store_changes(derived, changes))

        last_seen = (await store.latest_state_inputs(stacker)).last_seen
        until = None if last_seen is None else min(end, last_seen)
        await _replay(pipeline, store.iter_events([stacker], replay_start, end), write, until=until)
        kept = 0
        for incident in dismissed:
            stored = await derived.get_incident(incident.id)
            kept += stored is not None and stored.status == "dismissed"
        stops = [s for s in rebuilt.stops.values() if start <= s.started_at < end]
        return RecomputeReport(
            stops=len(stops),
            short=sum(s.short for s in stops),
            incidents=sum(start <= i.started_at < end for i in rebuilt.incidents.values()),
            anomalies=sum(start <= a.started_at < end for a in rebuilt.anomalies.values()),
            dismissals_kept=kept,
            dismissals_dropped=len(dismissed) - kept,
        )
    finally:
        await lock.release()


class DetectWorker:
    """Takes the writer lock, catches up, then follows the bus.

    Raw bus events are buffered while the catch-up runs (oldest dropped past `buffer_max`), then
    drained into the pipeline before the live feed continues; the pipeline drops the overlap. After
    that everything runs as supervised tasks: bus consumer, writer, 5-s ticker, heartbeat,
    retention, lock check and the stats log. A task that dies takes the worker down (the process
    exits, Docker restarts it); a write is retried 3 times and then counted in `write_dropped`; bus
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
        bus_source: Callable[[], AsyncIterator[BusMessage]],
        clock: SourceClock,
        *,
        tick_s: float = 5.0,
        heartbeat_s: float = 30.0,
        retention_s: float = 3600.0,
        stats_interval_s: float = 60.0,
        lock_check_s: float = 30.0,
        buffer_max: int = 100_000,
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

    @property
    def stats(self) -> dict[str, Any]:
        return {
            "received": self._received,
            "fed": self._fed,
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
        others = [spawn(self._consume_bus(), "detect-bus")]
        stats = asyncio.create_task(
            log_stats_every(self._stats_interval_s, "detect_stats", lambda: self.stats)
        )
        try:
            await self._catch_up()
            others += [
                spawn(self._tick_loop(), "detect-ticker"),
                spawn(self._heartbeat_loop(), "detect-heartbeat"),
                spawn(self._retention_loop(), "detect-retention"),
                spawn(self._lock_loop(), "detect-lock"),
            ]
            await asyncio.Event().wait()  # until cancelled: by a dead task or a shutdown signal
        finally:
            self._supervisor.draining = True
            for task in (stats, *others):
                task.cancel()
            self._queue.put_nowait(_END)
            _, pending = await asyncio.wait([writer], timeout=self._drain_timeout_s)
            for task in pending:
                task.cancel()
            await asyncio.gather(stats, writer, *others, return_exceptions=True)
            await self._sink.close()
            log.info("detect_stopped", **self.stats)

    async def _catch_up(self) -> None:
        self._caught_up = await catch_up(
            self._pipeline,
            self._store,
            self._derived,
            self._pipeline.stackers,
            datetime.now(UTC),
            self._write_changes,
        )
        if self._clock.mode == "replay" and self._catch_up_clock.observed:
            self._clock.observe(self._catch_up_clock.now())
        self._pipeline.use_clock(self._clock)
        log.info("detect_caught_up", events=self._caught_up)
        while self._buffer:
            for _ in range(min(FEED_CHUNK, len(self._buffer))):
                self._feed(self._buffer.popleft())
            await asyncio.sleep(0)
        self._live = True  # no await since the buffer was seen empty

    async def _consume_bus(self) -> None:
        async for message in self._bus_source():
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

    def _feed(self, event: BusEvent) -> None:
        try:
            changes = self._pipeline.feed(event)
        except Exception as exc:
            self._event_errors += 1
            log.error("detect_event_failed", error=repr(exc), exc_info=exc)
            return
        self._fed += 1
        self._enqueue(changes)

    def _enqueue(self, changes: DerivedChanges) -> None:
        if not changes.empty:
            self._queue.put_nowait(changes)

    async def _write_loop(self) -> None:
        while (changes := await self._queue.get()) is not _END:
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
            await self._refresh_dismissals()
            self._enqueue(self._pipeline.tick())

    async def _refresh_dismissals(self) -> None:
        """Dismissals happen in rca-api's table: tell the builder about the recent ones, so an
        incident dismissed since it was last written stays dismissed when rca-detect updates it."""
        now = self._clock.now()
        try:
            for stacker in self._pipeline.stackers:
                recent = await self._derived.dismissed(
                    stacker, now - DISMISSAL_LOOKBACK, now + _MICROSECOND
                )
                for incident in recent:
                    self._pipeline.mark_dismissed(incident.id)
        except Exception as exc:
            self._dismissal_errors += 1
            log.warning("dismissals_refresh_failed", error=repr(exc))

    async def _heartbeat_loop(self) -> None:
        while True:
            await self._sink.send([HeartbeatEvent(sent_at=datetime.now(UTC))])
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
        f"dismissals_dropped={report.dismissals_dropped}"
    )
    return 0


async def _run(settings: Settings) -> None:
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
        lambda: bus_subscribe(settings),
        SourceClock(settings.TWIN_SOURCE_MODE),
    )
    log.info("detect_started", mode=settings.TWIN_SOURCE_MODE, scope=settings.TWIN_RCA_SCOPE)
    try:
        await run_until_signalled(worker.run())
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
