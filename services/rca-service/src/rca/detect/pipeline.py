"""Detection pipeline: orders, de-duplicates and windows the event stream, and drives the tracker,
stop detector, anomaly engines and incident builder with it. Orchestration only; every status,
stop, incident and anomaly rule lives in those modules.

Results depend only on the event sequence (data times). The source clock only decides when a
running stop is old enough to become an incident and when an incident resolves.
"""

from dataclasses import dataclass, field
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
    Stop,
    TagBatch,
    TagPoint,
    derived_source,
)
from rca.core.template import Scope, StackerTemplate
from rca.detect.anomaly import AnomalyEngine
from rca.detect.incidents import BuilderResult, IncidentBuilder
from rca.detect.state import StateTracker
from rca.detect.stops import StopChange, StopDetector
from rca.ingest.store import stacker_of

DEDUPE_WINDOW = timedelta(minutes=15)
_PRUNE_EVERY = timedelta(minutes=1)


@dataclass(frozen=True)
class DerivedChanges:
    """Stops, incidents and anomalies that changed, one (the latest) copy per id."""

    stops: list[Stop] = field(default_factory=list)
    incidents: list[Incident] = field(default_factory=list)
    anomalies: list[Anomaly] = field(default_factory=list)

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


def _latest(earlier: list[Any], later: list[Any]) -> list[Any]:
    merged = {item.id: item for item in earlier}
    merged.update((item.id, item) for item in later)
    return list(merged.values())


def _event_key(event: AlarmEvent | ModeEvent) -> tuple:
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

    Dedupe: a tag point at or before the last one processed for its (asset, tag) is dropped; alarms
    and modes are dropped when the same event was seen within the last 15 min of event time.
    `duplicates` counts both; `skipped` is the anomaly engines' own count.

    Emit window: outputs that started before `emit_from[stacker]` or at/after `emit_until` are not
    returned, so pre-roll only warms state. Incidents seeded with `seed` are exempt, since they are
    stored ones that later stops may still extend.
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
        self._seen: dict[tuple, datetime] = {}
        self._newest_seen: datetime | None = None
        self._pruned_at: datetime | None = None
        self._sources: dict[int, DerivedSource] = {}
        self._seeded: set[UUID] = set()
        self.duplicates = 0

    @property
    def skipped(self) -> int:
        return sum(engine.skipped for engine in self._engines.values())

    def use_clock(self, clock: SourceClock) -> None:
        self._clock = clock
        self._tracker.use_clock(clock)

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
        return self._emit(changes.merge(self._ticked(now)))

    def merge_candidate(self, stacker: int) -> UUID | None:
        """Advisory: the incident a stop starting now would extend. Ask after feeding the event."""
        return self._builder.merge_candidate(stacker)

    def mark_dismissed(self, incident_id: UUID) -> None:
        self._builder.mark_dismissed(incident_id)

    def seed(self, incident: Incident, stops: list[Stop]) -> None:
        self._seeded.add(incident.id)
        self._builder.seed(incident, stops)

    def seed_dismissed(self, incidents: list[Incident]) -> None:
        self._builder.seed_dismissed(incidents)

    def seed_open_stop(self, stop: Stop) -> None:
        self._stops.seed_open(stop)

    def _trusted(self, point: TagPoint) -> TagPoint:
        ts = trusted_time(point.timestamp, point.gateway_ts)
        return point if ts == point.timestamp else point.model_copy(update={"timestamp": ts})

    def _feed_point(self, point: TagPoint) -> DerivedChanges:
        stacker = stacker_of(point.asset_path)
        if stacker not in self._stackers:
            return DerivedChanges()
        key = (point.asset_path, point.tag)
        last = self._last_point.get(key)
        if last is not None and point.timestamp <= last:
            self.duplicates += 1
            return DerivedChanges()
        self._last_point[key] = point.timestamp
        source = derived_source(point.source)
        self._sources[stacker] = source
        self._tracker.apply(TagBatch(items=[point]))
        return self._advance(stacker, source, point=point)

    def _feed_event(self, event: AlarmEvent | ModeEvent) -> DerivedChanges:
        if event.stacker not in self._stackers:
            return DerivedChanges()
        if self._is_repeat(event):
            self.duplicates += 1
            return DerivedChanges()
        source = derived_source(event.source)
        self._sources[event.stacker] = source
        self._tracker.apply(event)
        alarm = event if isinstance(event, AlarmEvent) else None
        return self._advance(event.stacker, source, alarm=alarm)

    def _advance(
        self,
        stacker: int,
        source: DerivedSource,
        *,
        point: TagPoint | None = None,
        alarm: AlarmEvent | None = None,
    ) -> DerivedChanges:
        now = self._clock.now()
        view = self._tracker.view(stacker, now)
        stop_changes = self._stops.alarm(alarm) if alarm is not None else []
        stop_changes += self._stops.update(view, now, source)
        changes = self._on_stops(stop_changes, now)
        if point is not None:
            running = view.status == "running"
            anomalies = self._engine(stacker).observe(point, running, source)
            changes = changes.merge(DerivedChanges(anomalies=anomalies))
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
            changes = changes.merge(
                DerivedChanges([stop, *result.stops], result.incidents, anomalies)
            )
        return changes

    def _ticked(self, now: datetime) -> DerivedChanges:
        result: BuilderResult = self._builder.tick(now)
        return DerivedChanges(result.stops, result.incidents)

    def _engine(self, stacker: int) -> AnomalyEngine:
        engine = self._engines.get(stacker)
        if engine is None:
            engine = self._engines[stacker] = AnomalyEngine(self._template, stacker)
        return engine

    def _is_repeat(self, event: AlarmEvent | ModeEvent) -> bool:
        key = _event_key(event)
        if key in self._seen:
            return True
        self._seen[key] = event.timestamp
        if self._newest_seen is None or event.timestamp > self._newest_seen:
            self._newest_seen = event.timestamp
        self._prune_seen(self._newest_seen)
        return False

    def _prune_seen(self, newest: datetime) -> None:
        if self._pruned_at is not None and newest - self._pruned_at < _PRUNE_EVERY:
            return
        self._pruned_at = newest
        cutoff = newest - DEDUPE_WINDOW
        self._seen = {key: ts for key, ts in self._seen.items() if ts >= cutoff}

    def _emit(self, changes: DerivedChanges) -> DerivedChanges:
        if changes.empty:
            return changes
        return DerivedChanges(
            [s for s in changes.stops if self._in_window(s.stacker, s.started_at)],
            [
                i
                for i in changes.incidents
                if i.id in self._seeded or self._in_window(i.stacker, i.started_at)
            ],
            [a for a in changes.anomalies if self._in_window(a.stacker, a.started_at)],
        )

    def _in_window(self, stacker: int, started_at: datetime) -> bool:
        low = self._emit_from.get(stacker)
        if low is not None and started_at < low:
            return False
        return self._emit_until is None or started_at < self._emit_until
