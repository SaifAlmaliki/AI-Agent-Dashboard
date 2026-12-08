"""Detection pipeline: orders, de-duplicates and windows the event stream, and drives the tracker,
stop detector, anomaly engines and incident builder with it. Orchestration only; every status,
stop, incident and anomaly rule lives in those modules.

Results depend only on the event sequence (data times). The source clock only decides when a
running stop is old enough to become an incident, when an incident resolves, and how long the
alarm/mode dedupe memory lasts.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from rca.core.clock import SourceClock, trusted_time
from rca.core.models import (
    AlarmEvent,
    Anomaly,
    BusEvent,
    DerivedSource,
    Incident,
    ModeEvent,
    StackerStatus,
    Stop,
    TagBatch,
    TagPoint,
    derived_source,
)
from rca.core.template import Scope, StackerTemplate
from rca.detect.anomaly import AnomalyEngine
from rca.detect.incidents import IncidentBuilder
from rca.detect.state import StackerView, StateTracker
from rca.detect.stops import StopChange, StopDetector
from rca.ingest.store import stacker_of

DEDUPE_WINDOW = timedelta(minutes=15)
_PRUNE_EVERY = timedelta(minutes=1)


@dataclass(frozen=True)
class DerivedChanges:
    """Stops, incidents and anomalies that changed, one (the latest) copy per id."""

    stops: tuple[Stop, ...] = ()
    incidents: tuple[Incident, ...] = ()
    anomalies: tuple[Anomaly, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.stops or self.incidents or self.anomalies)

    def merge(self, other: "DerivedChanges") -> "DerivedChanges":
        """`other` is later: its copy replaces an earlier one with the same id, in the earlier
        one's position."""
        if other.empty:
            return self
        return DerivedChanges(
            _latest(self.stops, other.stops),
            _latest(self.incidents, other.incidents),
            _latest(self.anomalies, other.anomalies),
        )


def _latest(earlier: Sequence[Any], later: Sequence[Any]) -> tuple[Any, ...]:
    merged = {item.id: item for item in earlier}
    merged.update((item.id, item) for item in later)
    return tuple(merged.values())


def _event_key(event: AlarmEvent | ModeEvent) -> tuple[object, ...]:
    if isinstance(event, AlarmEvent):
        return ("alarm", event.event_id, event.alert_number, event.state, event.timestamp)
    return ("mode", event.asset_path, event.timestamp, event.mode, event.state)


class DetectPipeline:
    """Feeds events, one tag point at a time in timestamp order, through the detectors.

    Per change: the tracker takes the event, the stop detector turns the new view into stop
    changes, each stop change goes to the incident builder, and only then the builder is ticked
    (so a stop that restarts at the merge boundary joins its incident instead of flickering
    resolved -> open). Tag points are first put through the clock-skew rule (`trusted_time`), so a
    far-future timestamp can neither move the clock nor shadow later points of its tag.

    Events of stackers outside the RCA scope only advance the source clock (like rca-api's, which
    follows every event) and tick the incident builder with it; they are not de-duplicated,
    detected on or returned.

    Dedupe: a tag point at or before the newest one processed for its (asset_path, tag) is dropped,
    also when it arrives in a later message (Review Focus 1 only covers the points of one message,
    which are sorted first). Alarms and modes are dropped when the same event was seen within the
    last 15 min of source-clock time. `duplicates` counts both; `skipped` is the anomaly engines'
    own count.

    An anomaly open on a stacker is closed when its status leaves `running`: at the start of a stop,
    at the data time of the point or event that suspended it, or, when `tick` finds it silent for
    longer than the freshness window, at its last data time.

    Emit window: outputs that started before `emit_from[stacker]` or at/after `emit_until` are not
    returned, so pre-roll only warms state. Incidents and stops seeded with `seed` or
    `seed_open_stop` (and incidents such a stop creates or joins) are stored ones that later
    events may extend or end: they are emitted whatever their start once the source clock has
    reached `emit_from` (before it the replayed pre-roll would only re-derive them from less data
    than the store has), as long as they started before `emit_until`; events after `emit_until`
    still extend them, so they come out with their final state.
    """

    def __init__(
        self,
        template: StackerTemplate,
        clock: SourceClock,
        freshness_s: int,
        rca_scope: Scope,
        *,
        emit_from: dict[int, datetime] | None = None,
        emit_until: datetime | None = None,
    ) -> None:
        self._template = template
        self._clock = clock
        self._tracker = StateTracker(template, freshness_s, clock)
        self._stops = StopDetector(template)
        self._builder = IncidentBuilder(template)
        self._engines: dict[int, AnomalyEngine] = {}
        self._stackers = tuple(
            n for n in range(1, template.stacker_count + 1) if rca_scope.matches(n)
        )
        self._emit_from = dict(emit_from or {})
        self._emit_until = emit_until
        self._last_point: dict[tuple[str, str], datetime] = {}
        self._seen: dict[tuple[object, ...], datetime] = {}
        self._pruned_at: datetime | None = None
        self._ticked_at: datetime | None = None
        self._sources: dict[int, DerivedSource] = {}
        self._statuses: dict[int, StackerStatus] = {}
        self._seeded: set[UUID] = set()
        self._seeded_stops: set[UUID] = set()
        self.duplicates = 0

    @property
    def skipped(self) -> int:
        return sum(engine.skipped for engine in self._engines.values())

    @property
    def stackers(self) -> list[int]:
        return list(self._stackers)

    @property
    def clock(self) -> SourceClock:
        return self._clock

    def use_clock(self, clock: SourceClock) -> None:
        self._clock = clock
        self._tracker.use_clock(clock)

    def set_emit_window(
        self, emit_from: dict[int, datetime] | None = None, emit_until: datetime | None = None
    ) -> None:
        """Replaces the emit window; no arguments opens it (what the live phase wants)."""
        self._emit_from = dict(emit_from or {})
        self._emit_until = emit_until

    def feed(self, event: BusEvent) -> DerivedChanges:
        if isinstance(event, TagBatch):
            points = sorted((self._trusted(p) for p in event.items), key=lambda p: p.timestamp)
            changes = DerivedChanges()
            for point in points:
                changes = changes.merge(self._feed_point(point))
            return changes
        return self._feed_event(event)

    def tick(self) -> DerivedChanges:
        self._tracker.tick()
        now = self._clock.now()
        changes = DerivedChanges()
        for stacker in self._stackers:
            view = self._tracker.view(stacker, now)
            source = self._sources.get(stacker, self._clock.mode)
            changes = changes.merge(self._on_stops(self._stops.update(view, now, source), now))
            changes = changes.merge(self._left_running(view, view.last_seen or now))
        return self._emit(changes.merge(self._ticked(now)))

    def merge_candidate(self, stacker: int) -> UUID | None:
        """Advisory: the incident a stop starting now would extend. Ask after feeding the event."""
        return self._builder.merge_candidate(stacker)

    def mark_dismissed(self, incident_id: UUID) -> None:
        self._builder.mark_dismissed(incident_id)

    def seed(self, incident: Incident, stops: list[Stop], *, rewrite: bool = False) -> None:
        """`rewrite`: the stored rows were deleted, so emit them again when replayed even if they
        come out unchanged."""
        self._seeded.add(incident.id)
        self._seeded_stops.update(stop.id for stop in stops)
        self._builder.seed(incident, stops, rewrite=rewrite)

    def seed_dismissed(self, incidents: list[Incident]) -> None:
        self._builder.seed_dismissed(incidents)

    def seed_open_stop(self, stop: Stop) -> None:
        self._seeded_stops.add(stop.id)
        self._stops.seed_open(stop)

    def _trusted(self, point: TagPoint) -> TagPoint:
        ts = trusted_time(point.timestamp, point.gateway_ts)
        return point if ts == point.timestamp else point.model_copy(update={"timestamp": ts})

    def _in_range(self, stacker: int | None) -> bool:
        return stacker is not None and 1 <= stacker <= self._template.stacker_count

    def _feed_point(self, point: TagPoint) -> DerivedChanges:
        stacker = stacker_of(point.asset_path)
        if stacker is None or not self._in_range(stacker):
            return DerivedChanges()
        self._clock.observe(point.timestamp)
        if stacker not in self._stackers:
            return self._clock_moved()
        key = (point.asset_path, point.tag)
        last = self._last_point.get(key)
        if last is not None and point.timestamp <= last:
            self.duplicates += 1
            return self._clock_moved()
        self._last_point[key] = point.timestamp
        source = derived_source(point.source)
        self._sources[stacker] = source
        self._tracker.apply(TagBatch(items=[point]))
        return self._advance(stacker, source, point.timestamp, point=point)

    def _feed_event(self, event: AlarmEvent | ModeEvent) -> DerivedChanges:
        if not self._in_range(event.stacker):
            return DerivedChanges()
        self._clock.observe(event.timestamp)
        if event.stacker not in self._stackers:
            return self._clock_moved()
        if self._is_repeat(event):
            self.duplicates += 1
            return self._clock_moved()
        source = derived_source(event.source)
        self._sources[event.stacker] = source
        self._tracker.apply(event)
        alarm = event if isinstance(event, AlarmEvent) else None
        return self._advance(event.stacker, source, event.timestamp, alarm=alarm)

    def _clock_moved(self) -> DerivedChanges:
        """An event that is not processed (out of scope, or a duplicate) may still have moved the
        clock: only the builder's time-driven changes."""
        now = self._clock.now()
        if now == self._ticked_at:
            return DerivedChanges()
        return self._emit(self._ticked(now))

    def _advance(
        self,
        stacker: int,
        source: DerivedSource,
        at: datetime,
        *,
        point: TagPoint | None = None,
        alarm: AlarmEvent | None = None,
    ) -> DerivedChanges:
        now = self._clock.now()
        view = self._tracker.view(stacker, now)
        stop_changes = self._stops.alarm(alarm) if alarm is not None else []
        stop_changes += self._stops.update(view, now, source)
        changes = self._on_stops(stop_changes, now)
        changes = changes.merge(self._left_running(view, at))
        if point is not None:
            anomalies = self._engine(stacker).observe(point, view.status == "running", source)
            changes = changes.merge(DerivedChanges(anomalies=tuple(anomalies)))
        return self._emit(changes.merge(self._ticked(now)))

    def _on_stops(self, stop_changes: list[StopChange], now: datetime) -> DerivedChanges:
        changes = DerivedChanges()
        for change in stop_changes:
            stop = change.stop
            anomalies = (
                self._engine(stop.stacker).stop_running(stop.started_at)
                if change.kind == "started"
                else []
            )
            result = self._builder.on_stop(change, now)
            if stop.id in self._seeded_stops:
                self._seeded.update(incident.id for incident in result.incidents)
            changes = changes.merge(
                DerivedChanges((stop, *result.stops), tuple(result.incidents), tuple(anomalies))
            )
        return changes

    def _left_running(self, view: StackerView, at: datetime) -> DerivedChanges:
        """Closes the stacker's open anomalies, at `at`, when its status just left `running`.
        (A stop start already closed them at the stop's start; closing again is a no-op.)"""
        previous = self._statuses.get(view.stacker)
        self._statuses[view.stacker] = view.status
        if previous != "running" or view.status == "running":
            return DerivedChanges()
        anomalies = self._engine(view.stacker).stop_running(at)
        return DerivedChanges(anomalies=tuple(anomalies))

    def _ticked(self, now: datetime) -> DerivedChanges:
        self._ticked_at = now
        result = self._builder.tick(now)
        return DerivedChanges(tuple(result.stops), tuple(result.incidents))

    def _engine(self, stacker: int) -> AnomalyEngine:
        engine = self._engines.get(stacker)
        if engine is None:
            engine = self._engines[stacker] = AnomalyEngine(self._template, stacker)
        return engine

    def _is_repeat(self, event: AlarmEvent | ModeEvent) -> bool:
        """The memory is aged by the source clock, not by event times: alarms and modes can arrive
        late, out of order or replayed, so event times neither bound the memory nor say how long
        ago a key was seen, while the source clock only moves forward."""
        key = _event_key(event)
        now = self._clock.now()
        seen_at = self._seen.get(key)
        if seen_at is not None and now - seen_at <= DEDUPE_WINDOW:
            return True
        self._seen[key] = now
        self._prune_seen(now)
        return False

    def _prune_seen(self, now: datetime) -> None:
        if self._pruned_at is not None and timedelta(0) <= now - self._pruned_at < _PRUNE_EVERY:
            return
        self._pruned_at = now
        cutoff = now - DEDUPE_WINDOW
        self._seen = {key: ts for key, ts in self._seen.items() if ts >= cutoff}

    def _emit(self, changes: DerivedChanges) -> DerivedChanges:
        if changes.empty:
            return changes
        return DerivedChanges(
            tuple(s for s in changes.stops if self._emits(s.id in self._seeded_stops, s)),
            tuple(i for i in changes.incidents if self._emits(i.id in self._seeded, i)),
            tuple(a for a in changes.anomalies if self._in_window(a.stacker, a.started_at)),
        )

    def _emits(self, seeded: bool, item: Stop | Incident) -> bool:
        """A seeded item is a stored one that later events extend, so it is judged by the clock
        for the lower bound (before it the pre-roll only re-derives it from less data) and by its
        own start for the upper one: once admitted it is written with its final state, however
        late that is reached."""
        if seeded:
            return self._after_from(item.stacker, self._clock.now()) and self._before_until(
                item.started_at
            )
        return self._in_window(item.stacker, item.started_at)

    def _in_window(self, stacker: int, at: datetime) -> bool:
        return self._after_from(stacker, at) and self._before_until(at)

    def _after_from(self, stacker: int, at: datetime) -> bool:
        low = self._emit_from.get(stacker)
        return low is None or at >= low

    def _before_until(self, at: datetime) -> bool:
        return self._emit_until is None or at < self._emit_until
