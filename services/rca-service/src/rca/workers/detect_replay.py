"""Replaying stored events through a `DetectPipeline`: catch-up after a start and `recompute` of a
past range. Replays run on an event-driven clock and tick the pipeline every 5 s of event time,
exactly as the live ticker does, so replayed results match what operators saw."""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, NamedTuple
from uuid import UUID

import structlog

from rca.core.clock import ALARM_LOOKBACK, LATE_ALARM_WINDOW, MAX_SKEW, SourceClock
from rca.core.lock import LOCK_BUSY_MESSAGE, Lock, WriterLockBusy
from rca.core.models import Anomaly, BusEvent, Incident, Stop, TagBatch
from rca.core.settings import Settings
from rca.core.template import Scope, StackerTemplate
from rca.detect.pipeline import DerivedChanges, DetectPipeline
from rca.ingest.derived import DerivedStore
from rca.ingest.store import MICROSECOND, TimeSeriesStore

# How long before the first emitted item a replay starts, so the detectors warm up on what a live
# run had. The EWMA baseline stays frozen while a level is flagged, for up to `rebaseline_s`
# (30 min by default), so a replay that starts inside such a period seeds on the shifted level; it
# has to start before the period began, and the baseline before that needs min_samples and some
# 300 samples to forget its seed, counted on *running* samples only. A stacker that runs a third
# of the time (the 19 Nov replay) makes that more than the 2 x 30 min the rule of thumb gives.
# Measured on that replay, restart vs live: 60 min changed 4 scores, 90 min added an anomaly, 120
# min (and 180, 300) reproduced every row.
PRE_ROLL = timedelta(minutes=120)
EMIT_LEAD = timedelta(minutes=10)
# A stop stays open to a late alarm for `LATE_ALARM_WINDOW` after it ended, and the alarm can be
# stamped `ALARM_LOOKBACK` before it started: a stop that old, counted from the newest data, can
# still be revised by an alarm that was stored after rca-detect last wrote it.
LATE_REVISION_REACH = LATE_ALARM_WINDOW + ALARM_LOOKBACK
STATE_LOOKBACK = timedelta(hours=1)
REPLAY_TICK = timedelta(seconds=5)
STORED_STOPS_LIMIT = 100_000

log = structlog.get_logger()

WriteChanges = Callable[[DerivedChanges], Awaitable[Any]]
Guard = Callable[[Callable[[], Awaitable[Any]], str], Awaitable[bool]]
Seeds = list[tuple[Incident, list[Stop]]]


@dataclass(frozen=True)
class RecomputeReport:
    stops: int
    short: int
    incidents: int
    anomalies: int
    dismissals_kept: int
    dismissals_dropped: int
    event_errors: int = 0


class ReplayResult(NamedTuple):
    events: int
    errors: int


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


def event_time(event: BusEvent) -> datetime | None:
    if isinstance(event, TagBatch):
        return max((p.timestamp for p in event.items), default=None)
    return event.timestamp


async def _replay(
    pipeline: DetectPipeline,
    events: AsyncIterator[BusEvent],
    write: WriteChanges,
    *,
    until: datetime | None = None,
) -> ReplayResult:
    """Feeds stored events in order and ticks the pipeline every 5 s of event time (before the
    event that crosses the tick), up to `until` once the events run out. An event the pipeline
    cannot take is logged, counted and skipped, so one bad stored event cannot keep rca-detect
    from starting; a failing `write` is not caught."""
    clock = pipeline.clock
    if clock.mode != "replay":
        raise ValueError("replaying stored events needs an event-driven (replay-mode) clock")
    next_tick: datetime | None = None
    count = errors = 0

    async def run(step: Callable[[], DerivedChanges], at: datetime | None) -> None:
        nonlocal errors
        try:
            changes = step()
        except Exception as exc:
            errors += 1
            log.error(
                "detect_event_failed",
                at=None if at is None else at.isoformat(),
                error=repr(exc),
                exc_info=exc,
            )
            return
        if not changes.empty:
            await write(changes)

    async def tick_to(limit: datetime) -> None:
        nonlocal next_tick
        while next_tick is not None and next_tick <= limit:
            clock.observe(next_tick)
            await run(pipeline.tick, next_tick)
            next_tick += REPLAY_TICK

    async for event in events:
        at = event_time(event)
        if at is not None:
            if next_tick is None:
                next_tick = at + REPLAY_TICK
            await tick_to(at)
        await run(lambda event=event: pipeline.feed(event), at)
        count += 1
    if until is not None:
        await tick_to(until)
    return ReplayResult(count, errors)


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
    stored = await derived.stops(
        stacker, start=replay_start, end=upto, include_short=True, limit=STORED_STOPS_LIMIT
    )
    if len(stored) >= STORED_STOPS_LIMIT:
        log.warning("stored_stops_limit_hit", stacker=stacker, limit=STORED_STOPS_LIMIT)
    for stop in stored:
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
    last_seen = (await store.latest_state_inputs(stacker)).last_seen
    if latest_stop is None:
        if last_seen is None:
            return None
        latest_stop = last_seen - STATE_LOOKBACK
    emit_from = latest_stop - EMIT_LEAD
    if last_seen is not None:
        emit_from = min(emit_from, last_seen - LATE_REVISION_REACH)
    return emit_from


async def _replay_start(derived: DerivedStore, stackers: list[int], start: datetime) -> datetime:
    """Moves `start` back to the start of any stored stop that is running at it, so the detector
    derives that stop whole, with its real start and id, instead of a truncated copy that matches
    no stored row (a copy could join the wrong incident). The new start can fall inside the stop
    of another stacker, so this repeats until it is stable."""
    while True:
        spanning = [await derived.stop_spanning(stacker, start) for stacker in stackers]
        earliest = min((s.started_at for s in spanning if s is not None), default=None)
        if earliest is None:
            return start
        start = earliest


async def catch_up(
    pipeline: DetectPipeline,
    store: TimeSeriesStore,
    derived: DerivedStore,
    stackers: list[int],
    now: datetime,
    write: WriteChanges,
) -> ReplayResult:
    """Replays what the stored events say happened since each stacker's latest stored stop (10 min
    before it; an hour before its last event when it has none, and never later than a late alarm
    can still revise a stop before its last event) and `write`s every change. The replay starts
    `PRE_ROLL` earlier, or at the start of the stored stop that spans that instant. Events are read
    up to `now` plus the clock-skew allowance: a stacker's PLC clock may run that far ahead of the
    gateway. Returns the number of events replayed and of those skipped as failing. The pipeline
    needs an event-driven clock; its emit window is reopened afterwards."""
    starts: dict[int, datetime] = {}
    for stacker in stackers:
        start = await _emit_start(store, derived, stacker)
        if start is not None:
            starts[stacker] = start
    if not starts:
        return ReplayResult(0, 0)
    replay_start = await _replay_start(derived, list(starts), min(starts.values()) - PRE_ROLL)
    upto = now + MAX_SKEW + MICROSECOND
    for stacker, emit_from in starts.items():
        _apply_seeds(pipeline, await _load_seeds(derived, stacker, replay_start, emit_from, upto))
    pipeline.set_emit_window(starts)
    try:
        events = store.iter_events(list(starts), replay_start, upto)
        return await _replay(pipeline, events, write)
    finally:
        pipeline.set_emit_window()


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
    stored events (also those after `end`, so nothing is left half-open). Dismissed incidents are
    seeded with their stored stops (read before the delete), so they come back with the same id,
    dismissal and stops; one the new run no longer produces is dropped. The replay starts
    `PRE_ROLL` before `start`, or at the start of the stored stop that spans that instant (as in
    `catch_up`: a truncated copy of that stop would form a group that is never written and take
    a later stop into it). Nothing is published on the bus.

    Dismissals are read and the rows deleted in separate transactions, and a transaction cannot
    span the replay (the store protocol commits each call), so recompute assumes no dismissals
    while it runs: one made between the read and the delete is lost with the deleted row, and one
    attempted while the rows are gone gets a 404 (once the replay has re-created a row, a dismissal
    sticks: the store never overwrites it). The operator runs it with rca-detect stopped, at a
    quiet time."""
    if not await lock.acquire():
        raise WriterLockBusy(LOCK_BUSY_MESSAGE)
    try:
        replay_start = await _replay_start(derived, [stacker], start - PRE_ROLL)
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

        # A stop or incident that started before `end` is rebuilt with its final state, so the
        # replay reads on past `end` to the stacker's newest stored event and ticks up to it.
        last_seen = (await store.latest_state_inputs(stacker)).last_seen
        horizon = end if last_seen is None else max(end, last_seen + MICROSECOND)
        events = store.iter_events([stacker], replay_start, horizon)
        replayed = await _replay(pipeline, events, write, until=last_seen)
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
            event_errors=replayed.errors,
        )
    finally:
        await lock.release()
