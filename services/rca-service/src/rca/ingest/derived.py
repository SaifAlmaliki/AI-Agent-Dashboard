from datetime import datetime
from typing import NamedTuple, Protocol, runtime_checkable
from uuid import UUID

from rca.core.models import Anomaly, Incident, IncidentStatus, Stop

# Columns of a dismissed incident that an upsert never overwrites (a dismissal is final).
DISMISSAL = ("status", "dismissed_by", "dismissed_by_sub", "dismissed_at", "dismiss_reason")


class IncidentNotFound(Exception):
    pass


class AlreadyDismissed(Exception):
    pass


class DeleteCounts(NamedTuple):
    stops: int
    incidents: int
    anomalies: int


@runtime_checkable
class DerivedStore(Protocol):
    async def upsert_stop(self, stop: Stop) -> None: ...

    async def upsert_anomaly(self, a: Anomaly) -> None: ...

    async def upsert_incident(self, inc: Incident) -> Incident: ...

    async def stops(
        self, stacker: int | None, start: datetime, end: datetime, include_short: bool, limit: int
    ) -> list[Stop]:
        """Newest first, the stops that *started* in `[start, end)` (unlike `incidents` and
        `anomalies`, which also return those still running into the window: the detector's replay
        deletes and re-derives by start time)."""
        ...

    async def stops_for_incident(self, incident_id: UUID) -> list[Stop]: ...

    async def incidents(
        self,
        stacker: int | None,
        status: IncidentStatus | None,
        start: datetime,
        end: datetime,
        limit: int,
    ) -> list[Incident]: ...

    async def get_incident(self, id: UUID) -> Incident | None: ...

    async def latest_incident(self, stacker: int, before: datetime) -> Incident | None: ...

    async def dismissed(self, stacker: int, start: datetime, end: datetime) -> list[Incident]: ...

    async def anomalies(
        self,
        stacker: int | None,
        start: datetime,
        end: datetime,
        limit: int,
        tags: list[str] | None = None,
        oldest_first: bool = False,
    ) -> list[Anomaly]:
        """Newest first, or oldest first with `oldest_first` (then `limit` keeps the start of the
        window)."""
        ...

    async def latest_stop_start(self, stacker: int) -> datetime | None: ...

    async def stop_spanning(self, stacker: int, at: datetime) -> Stop | None:
        """The stacker's stop that started before `at` and was still running at it (ended after
        it, or not ended): what a replay starting at `at` would cut in two."""
        ...

    async def dismiss(
        self, id: UUID, by_name: str, by_sub: str, reason: str, at: datetime
    ) -> Incident: ...

    async def delete_derived(
        self, stacker: int, start: datetime, end: datetime
    ) -> DeleteCounts: ...

    async def purge_before(self, cutoff: datetime) -> DeleteCounts: ...

    async def ping(self) -> bool: ...


def overlaps(
    started_at: datetime, ended_at: datetime | None, start: datetime, end: datetime
) -> bool:
    """Interval [started_at, ended_at] (open-ended when `ended_at` is None) meets [start, end)."""
    return started_at < end and (ended_at is None or ended_at >= start)
