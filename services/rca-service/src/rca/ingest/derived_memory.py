from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from rca.core.models import Anomaly, DetectorName, Incident, IncidentStatus, Stop
from rca.ingest.derived import (
    DISMISSAL,
    AlreadyDismissed,
    DeleteCounts,
    IncidentNotFound,
    overlaps,
)


def _newest_first(row: Stop | Incident | Anomaly) -> tuple[float, str]:
    return (-row.started_at.timestamp(), str(row.id))


def _oldest_first(row: Stop | Incident | Anomaly) -> tuple[float, str]:
    return (row.started_at.timestamp(), str(row.id))


class InMemoryDerivedStore:
    """Reference implementation of DerivedStore; the Timescale store must behave the same."""

    def __init__(self) -> None:
        self._stops: dict[tuple[int, datetime], Stop] = {}
        self._incidents: dict[UUID, Incident] = {}
        self._anomalies: dict[tuple[int, str, DetectorName, datetime], Anomaly] = {}

    async def ping(self) -> bool:
        return True

    async def upsert_stop(self, stop: Stop) -> None:
        key = (stop.stacker, stop.started_at)
        current = self._stops.get(key)
        if stop.incident_id is None and current is not None:
            stop = stop.model_copy(update={"incident_id": current.incident_id})
        self._stops[key] = stop

    async def upsert_anomaly(self, a: Anomaly) -> None:
        self._anomalies[(a.stacker, a.tag, a.detector, a.started_at)] = a

    async def upsert_incident(self, inc: Incident) -> Incident:
        now = datetime.now(UTC)
        current = self._incidents.get(inc.id)
        update: dict[str, object] = {"created_at": now, "updated_at": now}
        if current is not None:
            update["created_at"] = current.created_at
            if current.status == "dismissed":
                update |= {field: getattr(current, field) for field in DISMISSAL}
        stored = inc.model_copy(update=update)
        self._incidents[inc.id] = stored
        return stored

    async def stops(
        self, stacker: int | None, start: datetime, end: datetime, include_short: bool, limit: int
    ) -> list[Stop]:
        found = [
            s
            for s in self._stops.values()
            if (stacker is None or s.stacker == stacker)
            and start <= s.started_at < end
            and (include_short or not s.short)
        ]
        found.sort(key=_newest_first)
        return found[:limit]

    async def stops_for_incident(self, incident_id: UUID) -> list[Stop]:
        found = [s for s in self._stops.values() if s.incident_id == incident_id]
        return sorted(found, key=lambda s: s.started_at)

    async def incidents(
        self,
        stacker: int | None,
        status: IncidentStatus | None,
        start: datetime,
        end: datetime,
        limit: int,
    ) -> list[Incident]:
        found = [
            i
            for i in self._incidents.values()
            if (stacker is None or i.stacker == stacker)
            and (status is None or i.status == status)
            and overlaps(i.started_at, i.ended_at, start, end)
        ]
        found.sort(key=_newest_first)
        return found[:limit]

    async def get_incident(self, id: UUID) -> Incident | None:
        return self._incidents.get(id)

    async def latest_incident(self, stacker: int, before: datetime) -> Incident | None:
        found = [
            i for i in self._incidents.values() if i.stacker == stacker and i.started_at < before
        ]
        return max(found, key=lambda i: i.started_at, default=None)

    async def dismissed(self, stacker: int, start: datetime, end: datetime) -> list[Incident]:
        found = [
            i
            for i in self._incidents.values()
            if i.stacker == stacker and i.status == "dismissed" and start <= i.started_at < end
        ]
        return sorted(found, key=lambda i: i.started_at)

    async def anomalies(
        self,
        stacker: int | None,
        start: datetime,
        end: datetime,
        limit: int,
        tags: list[str] | None = None,
        oldest_first: bool = False,
    ) -> list[Anomaly]:
        found = [
            a
            for a in self._anomalies.values()
            if (stacker is None or a.stacker == stacker)
            and (tags is None or a.tag in tags)
            and overlaps(a.started_at, a.ended_at, start, end)
        ]
        found.sort(key=_oldest_first if oldest_first else _newest_first)
        return found[:limit]

    async def latest_stop_start(self, stacker: int) -> datetime | None:
        return max(
            (s.started_at for s in self._stops.values() if s.stacker == stacker), default=None
        )

    async def stop_spanning(self, stacker: int, at: datetime) -> Stop | None:
        return next(
            (
                s
                for s in self._stops.values()
                if s.stacker == stacker
                and s.started_at < at
                and (s.ended_at is None or s.ended_at > at)
            ),
            None,
        )

    async def dismiss(
        self, id: UUID, by_name: str, by_sub: str, reason: str, at: datetime
    ) -> Incident:
        current = self._incidents.get(id)
        if current is None:
            raise IncidentNotFound(str(id))
        if current.status == "dismissed":
            raise AlreadyDismissed(str(id))
        stored = current.model_copy(
            update={
                "status": "dismissed",
                "dismissed_by": by_name,
                "dismissed_by_sub": by_sub,
                "dismissed_at": at,
                "dismiss_reason": reason,
                "updated_at": datetime.now(UTC),
            }
        )
        self._incidents[id] = stored
        return stored

    async def delete_derived(self, stacker: int, start: datetime, end: datetime) -> DeleteCounts:
        return self._delete(lambda s, t: s == stacker and start <= t < end)

    async def purge_before(self, cutoff: datetime) -> DeleteCounts:
        return self._delete(lambda _, t: t < cutoff)

    def _delete(self, doomed: Callable[[int, datetime], bool]) -> DeleteCounts:
        counts = []
        for table in (self._stops, self._incidents, self._anomalies):
            keys = [key for key, row in table.items() if doomed(row.stacker, row.started_at)]
            for key in keys:
                del table[key]
            counts.append(len(keys))
        return DeleteCounts(*counts)
