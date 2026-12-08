import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import structlog

from rca.core.models import Incident, Stop, incident_id
from rca.core.template import StackerTemplate
from rca.detect.stops import LATE_ALARM_WINDOW, StopChange

REEMIT_EVERY = timedelta(seconds=30)
ORPHAN_DISMISSAL_KEPT = timedelta(days=1)
_TITLE_CUT = re.compile(r"(?:\s/\s)?(?:GVL_|\bDE:)")
_DISMISSAL_FIELDS = ("status", "dismissed_by", "dismissed_by_sub", "dismissed_at", "dismiss_reason")

log = structlog.get_logger()


def incident_title(first_alarm: str | None, stacker: int) -> str:
    """The alarm text up to its `GVL_` tag or German `DE:` translation; a stop with no alarm
    context gets a generic title."""
    text = first_alarm or ""
    cut = _TITLE_CUT.search(text)
    if cut is not None:
        text = text[: cut.start()]
    return text.strip().rstrip("/").strip() or f"Stop on stacker {stacker:02d}"


@dataclass
class BuilderResult:
    """`incidents` changed (to upsert and publish); `stops` are copies that carry `incident_id`."""

    incidents: list[Incident] = field(default_factory=list)
    stops: list[Stop] = field(default_factory=list)


@dataclass
class _Group:
    incident: Incident
    stops: dict[UUID, Stop]
    emitted_at: datetime | None = None

    @property
    def stacker(self) -> int:
        return self.incident.stacker


class IncidentBuilder:
    """Groups stops into incidents, one stacker at a time.

    An incident is created once a stop has run `stop_min_s` (or ended at least that long). Any stop
    that starts within `incident_merge_s` of the end of the stacker's latest non-dismissed incident
    joins it, however short; a short stop that nothing precedes is only logged. An incident
    resolves `incident_merge_s` after its last stop ended. Ids come from the first stop's data
    time; `now` only drives creation, downtime of a running stop, re-emission and resolution, and
    it is the time of the stacker the stop or incident belongs to (its own data clock, chosen by
    the caller), never another stacker's. A revised copy of an ended stop (late alarm) updates the
    stored stop and the incident's derived fields, also once the incident is resolved; it never
    reopens, re-merges or re-statuses it.
    """

    def __init__(self, template: StackerTemplate) -> None:
        self._stop_min_s = template.stop_min_s
        self._merge = timedelta(seconds=template.incident_merge_s)
        self._groups: dict[int, list[_Group]] = {}
        self._by_incident: dict[UUID, _Group] = {}
        self._by_stop: dict[UUID, _Group] = {}
        self._pending: dict[int, Stop] = {}
        self._dismissal: dict[UUID, dict[str, Any]] = {}
        self._orphaned: dict[UUID, datetime] = {}
        self._rewrite: set[UUID] = set()
        self._seen: dict[int, datetime] = {}

    def on_stop(self, change: StopChange, now: datetime) -> BuilderResult:
        """`now` is the stop's stacker's time (see the class docstring)."""
        stop = change.stop
        result = BuilderResult()
        self._observe(stop.stacker, now)
        group = self._by_stop.get(stop.id)
        if group is not None:
            self._update_member(group, stop, now, result)
            return result
        if stop.ended_at is not None and change.kind == "updated":
            return result  # a revised stop that never became part of an incident
        pending = self._pending.get(stop.stacker)
        if pending is None or pending.id != stop.id:
            joinable = self._joinable(stop.stacker, stop.started_at)
            if joinable is not None:
                self._join(joinable, stop, now, result)
                return result
        if stop.ended_at is None:
            self._pending[stop.stacker] = stop
        else:
            self._pending.pop(stop.stacker, None)
        if self._qualifies(stop, now):
            self._create(stop, now, result)
        return result

    def tick(
        self, now: datetime, stacker_now: Callable[[int], datetime] | None = None
    ) -> BuilderResult:
        """`now` is the shared source clock (it ages the dismissals); `stacker_now` gives each
        stacker's own time for everything decided about its stops and incidents (default: `now`)."""
        result = BuilderResult()
        of = stacker_now or (lambda _stacker: now)
        for stacker in {*self._groups, *self._pending}:
            self._observe(stacker, of(stacker))
        for stop in list(self._pending.values()):
            if self._qualifies(stop, of(stop.stacker)):
                self._create(stop, of(stop.stacker), result)
        for group in list(self._by_incident.values()):
            self._advance(group, of(group.stacker), result)
            if self._expired(group, of(group.stacker)):
                self._forget(group)
        self._prune_dismissals(now)
        return result

    def merge_candidate(self, stacker: int) -> UUID | None:
        """The incident a stop starting now would extend: the stacker's latest non-dismissed
        incident, if it is running or ended within the merge window of the newest time seen for
        that stacker (the same rule `on_stop` joins by, so a resolved one still counts until the
        window closes)."""
        group = self._latest(stacker)
        if group is None:
            return None
        seen = self._seen.get(stacker)
        if group.incident.ended_at is not None and seen is not None:
            if self._joinable(stacker, seen) is None:
                return None
        return group.incident.id

    def mark_dismissed(self, incident_id: UUID) -> None:
        self._dismissal.setdefault(incident_id, {"status": "dismissed"})
        group = self._by_incident.get(incident_id)
        if group is not None:
            group.incident = group.incident.model_copy(update=self._dismissal[incident_id])

    def seed(self, incident: Incident, stops: list[Stop], *, rewrite: bool = False) -> None:
        """Load a stored incident with its stored stops, replacing any group with the same id.
        A dismissed incident seeded this way keeps absorbing exactly its own stops when they are
        replayed, and nothing that started later. An incident whose stops were purged is skipped.
        With `rewrite` (the stored rows were deleted) the first replay of each stop, and of the
        incident, is returned even when it equals the stored copy."""
        if incident.status == "dismissed":
            self.seed_dismissed([incident])
        if not stops:
            log.warning("incident_seed_skipped", incident=str(incident.id), reason="no stops")
            return
        previous = self._by_incident.get(incident.id)
        if previous is not None:
            self._unregister(previous)
        linked = {
            s.id: s.model_copy(update={"incident_id": incident.id})
            for s in sorted(stops, key=lambda s: s.started_at)
        }
        self._register(_Group(incident=incident, stops=linked))
        if rewrite:
            self._rewrite.update((incident.id, *linked))

    def seed_dismissed(self, incidents: list[Incident]) -> None:
        """Mark incidents dismissed whose stops are not known (they are then emitted dismissed
        when re-created, but replayed stops that joined them live will not rejoin). Prefer `seed`
        with the stored stops."""
        for incident in incidents:
            self._dismissal[incident.id] = {f: getattr(incident, f) for f in _DISMISSAL_FIELDS}
            group = self._by_incident.get(incident.id)
            if group is not None:
                group.incident = group.incident.model_copy(update=self._dismissal[incident.id])

    def _qualifies(self, stop: Stop, now: datetime) -> bool:
        if stop.ended_at is None:
            return (now - stop.started_at).total_seconds() >= self._stop_min_s
        return stop.duration_s is not None and stop.duration_s >= self._stop_min_s

    def _latest(self, stacker: int) -> _Group | None:
        return max(
            (g for g in self._groups.get(stacker, []) if g.incident.id not in self._dismissal),
            key=lambda g: g.incident.started_at,
            default=None,
        )

    def _joinable(self, stacker: int, started_at: datetime) -> _Group | None:
        group = self._latest(stacker)
        if group is None or group.incident.ended_at is None:
            return None
        if started_at - group.incident.ended_at > self._merge:
            return None
        return group

    def _observe(self, stacker: int, now: datetime) -> None:
        seen = self._seen.get(stacker)
        self._seen[stacker] = now if seen is None else max(seen, now)

    def _create(self, stop: Stop, now: datetime, result: BuilderResult) -> None:
        incident = Incident(
            id=incident_id(stop.stacker, stop.started_at),
            stacker=stop.stacker,
            title="",
            started_at=stop.started_at,
            ended_at=None,
            downtime_s=0.0,
            stop_count=1,
            manual=False,
            status="open",
            source=stop.source,
        )
        group = _Group(incident=incident, stops={})
        self._add_stop(group, stop, result)
        self._register(group)
        self._apply(group, now, result, force=True)

    def _join(self, group: _Group, stop: Stop, now: datetime, result: BuilderResult) -> None:
        self._add_stop(group, stop, result)
        self._by_stop[stop.id] = group
        self._apply(group, now, result, force=True, reopen=True)

    def _update_member(
        self, group: _Group, stop: Stop, now: datetime, result: BuilderResult
    ) -> None:
        linked = stop.model_copy(update={"incident_id": group.incident.id})
        if linked != group.stops[stop.id] or stop.id in self._rewrite:
            group.stops[stop.id] = linked
            result.stops.append(linked)
            self._rewrite.discard(stop.id)
        self._apply(group, now, result, force=group.incident.id in self._rewrite)
        self._rewrite.discard(group.incident.id)

    def _add_stop(self, group: _Group, stop: Stop, result: BuilderResult) -> None:
        linked = stop.model_copy(update={"incident_id": group.incident.id})
        group.stops[stop.id] = linked
        result.stops.append(linked)
        self._pending.pop(stop.stacker, None)

    def _register(self, group: _Group) -> None:
        self._groups.setdefault(group.stacker, []).append(group)
        self._by_incident[group.incident.id] = group
        for stop_id in group.stops:
            self._by_stop[stop_id] = group

    def _apply(
        self,
        group: _Group,
        now: datetime,
        result: BuilderResult,
        *,
        force: bool = False,
        reopen: bool = False,
    ) -> None:
        old = group.incident
        new = self._derive(group, now, reopen)
        group.incident = new
        running = new.ended_at is None
        baseline = new.model_copy(update={"downtime_s": old.downtime_s}) if running else new
        if force or baseline != old:
            result.incidents.append(new)
            group.emitted_at = now

    def _derive(self, group: _Group, now: datetime, reopen: bool) -> Incident:
        stops = list(group.stops.values())
        first, last = stops[0], stops[-1]
        update: dict[str, Any] = {
            "title": incident_title(first.first_alarm, group.stacker),
            "started_at": first.started_at,
            "ended_at": last.ended_at,
            "downtime_s": sum(((s.ended_at or now) - s.started_at).total_seconds() for s in stops),
            "stop_count": len(stops),
            "manual": any(s.manual for s in stops),
            "source": first.source,
        }
        if reopen or last.ended_at is None:
            update["status"] = "open"
        update |= self._dismissal.get(group.incident.id, {})
        return group.incident.model_copy(update=update)

    def _advance(self, group: _Group, now: datetime, result: BuilderResult) -> None:
        incident = group.incident
        if incident.ended_at is None:
            if group.emitted_at is None or now - group.emitted_at >= REEMIT_EVERY:
                self._apply(group, now, result, force=True)
        elif incident.status == "open" and now - incident.ended_at >= self._merge:
            group.incident = incident.model_copy(update={"status": "resolved"})
            result.incidents.append(group.incident)
            group.emitted_at = now

    def _unregister(self, group: _Group) -> None:
        self._groups[group.stacker] = [g for g in self._groups[group.stacker] if g is not group]
        del self._by_incident[group.incident.id]
        self._rewrite.discard(group.incident.id)
        for stop_id in group.stops:
            del self._by_stop[stop_id]
            self._rewrite.discard(stop_id)

    def _forget(self, group: _Group) -> None:
        self._unregister(group)
        self._dismissal.pop(group.incident.id, None)
        self._orphaned.pop(group.incident.id, None)

    def _prune_dismissals(self, now: datetime) -> None:
        """Dismissals without a live group (ids the worker re-announces each tick, or seeded without
        stops) are kept for a day of source time, then dropped."""
        for iid in list(self._dismissal):
            if iid in self._by_incident:
                self._orphaned.pop(iid, None)
            elif now - self._orphaned.setdefault(iid, now) >= ORPHAN_DISMISSAL_KEPT:
                del self._dismissal[iid]
                del self._orphaned[iid]

    def _expired(self, group: _Group, now: datetime) -> bool:
        ended_at = group.incident.ended_at
        return ended_at is not None and now - ended_at >= self._merge + LATE_ALARM_WINDOW
