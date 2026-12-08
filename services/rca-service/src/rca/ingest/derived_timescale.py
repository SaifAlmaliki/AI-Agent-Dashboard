from datetime import datetime
from typing import Any, TypeVar
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import TextClause, text
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.db import ping_engine
from rca.core.models import Anomaly, Incident, IncidentStatus, Stop
from rca.ingest.derived import DISMISSAL, AlreadyDismissed, DeleteCounts, IncidentNotFound
from rca.ingest.timescale import ANOMALIES, INCIDENTS, STOPS

M = TypeVar("M", bound=BaseModel)


def _columns(model: type[BaseModel]) -> str:
    return ", ".join(model.model_fields)


def _upsert(
    table: str, model: type[BaseModel], key: tuple[str, ...], keep_if_null: tuple[str, ...] = ()
) -> TextClause:
    """`keep_if_null` columns keep the stored value when the new row has none."""
    names = list(model.model_fields)
    updated = [n for n in names if n != "id" and n not in key]
    assignments = [
        f"{n} = COALESCE(EXCLUDED.{n}, current.{n})" if n in keep_if_null else f"{n} = EXCLUDED.{n}"
        for n in updated
    ]
    return text(
        f"""
        INSERT INTO {table} AS current ({", ".join(names)})
        VALUES ({", ".join(f":{n}" for n in names)})
        ON CONFLICT ({", ".join(key)}) DO UPDATE SET
            {", ".join(assignments)}
        """
    )


# Same rule as derived.overlaps(): [started_at, ended_at] (open-ended while ended_at is NULL) meets
# [:start, :end).
_OVERLAP = "started_at < :end AND (ended_at IS NULL OR ended_at >= :start)"

_STOP_COLUMNS = _columns(Stop)
_INCIDENT_COLUMNS = _columns(Incident)
_ANOMALY_COLUMNS = _columns(Anomaly)

# A revision of a stop that reaches the store without its incident (one that never joined an
# incident when it ended, or a stop the builder no longer holds) must not unlink a stored link.
_UPSERT_STOP = _upsert(STOPS, Stop, ("stacker", "started_at"), keep_if_null=("incident_id",))
_UPSERT_ANOMALY = _upsert(ANOMALIES, Anomaly, ("stacker", "tag", "detector", "started_at"))

# created_at and updated_at are never taken from the model: the row's own clock stamps them. A
# dismissal is final: later updates from rca-detect change the numbers, never status or who/why.
_INCIDENT_INPUTS = [n for n in Incident.model_fields if n not in ("created_at", "updated_at")]
_KEPT_ONCE_DISMISSED = ",\n".join(
    f"{n} = CASE WHEN current.status = 'dismissed' THEN current.{n} ELSE EXCLUDED.{n} END"
    for n in DISMISSAL
)
_PLAIN_UPDATES = ",\n".join(
    f"{n} = EXCLUDED.{n}"
    for n in _INCIDENT_INPUTS
    if n not in ("id", "stacker", "started_at", *DISMISSAL)
)
_UPSERT_INCIDENT = text(
    f"""
    INSERT INTO {INCIDENTS} AS current ({", ".join(_INCIDENT_INPUTS)})
    VALUES ({", ".join(f":{n}" for n in _INCIDENT_INPUTS)})
    ON CONFLICT (id) DO UPDATE SET
        {_PLAIN_UPDATES},
        {_KEPT_ONCE_DISMISSED},
        updated_at = now()
    RETURNING {_INCIDENT_COLUMNS}
    """
)
_DISMISS = text(
    f"""
    UPDATE {INCIDENTS}
    SET status = 'dismissed', dismissed_by = :by_name, dismissed_by_sub = :by_sub,
        dismissed_at = :at, dismiss_reason = :reason, updated_at = now()
    WHERE id = :id AND status <> 'dismissed'
    RETURNING {_INCIDENT_COLUMNS}
    """
)


class TimescaleDerivedStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def ping(self) -> bool:
        return await ping_engine(self._engine)

    async def upsert_stop(self, stop: Stop) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(_UPSERT_STOP, stop.model_dump())

    async def upsert_anomaly(self, a: Anomaly) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(_UPSERT_ANOMALY, a.model_dump())

    async def upsert_incident(self, inc: Incident) -> Incident:
        async with self._engine.begin() as conn:
            row = (await conn.execute(_UPSERT_INCIDENT, inc.model_dump())).one()
        return Incident(**row._mapping)

    async def stops(
        self, stacker: int | None, start: datetime, end: datetime, include_short: bool, limit: int
    ) -> list[Stop]:
        return await self._select(
            Stop,
            f"""
            SELECT {_STOP_COLUMNS} FROM {STOPS}
            WHERE (CAST(:stacker AS int) IS NULL OR stacker = :stacker)
              AND started_at >= :start AND started_at < :end
              AND (CAST(:include_short AS boolean) OR NOT short)
            ORDER BY started_at DESC, id
            LIMIT :limit
            """,
            {
                "stacker": stacker,
                "start": start,
                "end": end,
                "include_short": include_short,
                "limit": limit,
            },
        )

    async def stops_for_incident(self, incident_id: UUID) -> list[Stop]:
        return await self._select(
            Stop,
            f"SELECT {_STOP_COLUMNS} FROM {STOPS} WHERE incident_id = :incident_id "
            "ORDER BY started_at, id",
            {"incident_id": incident_id},
        )

    async def incidents(
        self,
        stacker: int | None,
        status: IncidentStatus | None,
        start: datetime,
        end: datetime,
        limit: int,
    ) -> list[Incident]:
        return await self._select(
            Incident,
            f"""
            SELECT {_INCIDENT_COLUMNS} FROM {INCIDENTS}
            WHERE (CAST(:stacker AS int) IS NULL OR stacker = :stacker)
              AND (CAST(:status AS text) IS NULL OR status = :status)
              AND {_OVERLAP}
            ORDER BY started_at DESC, id
            LIMIT :limit
            """,
            {"stacker": stacker, "status": status, "start": start, "end": end, "limit": limit},
        )

    async def get_incident(self, id: UUID) -> Incident | None:
        found = await self._select(
            Incident, f"SELECT {_INCIDENT_COLUMNS} FROM {INCIDENTS} WHERE id = :id", {"id": id}
        )
        return found[0] if found else None

    async def latest_incident(self, stacker: int, before: datetime) -> Incident | None:
        found = await self._select(
            Incident,
            f"""
            SELECT {_INCIDENT_COLUMNS} FROM {INCIDENTS}
            WHERE stacker = :stacker AND started_at < :before
            ORDER BY started_at DESC, id
            LIMIT 1
            """,
            {"stacker": stacker, "before": before},
        )
        return found[0] if found else None

    async def dismissed(self, stacker: int, start: datetime, end: datetime) -> list[Incident]:
        return await self._select(
            Incident,
            f"""
            SELECT {_INCIDENT_COLUMNS} FROM {INCIDENTS}
            WHERE stacker = :stacker AND status = 'dismissed'
              AND started_at >= :start AND started_at < :end
            ORDER BY started_at, id
            """,
            {"stacker": stacker, "start": start, "end": end},
        )

    async def anomalies(
        self,
        stacker: int | None,
        start: datetime,
        end: datetime,
        limit: int,
        tags: list[str] | None = None,
        oldest_first: bool = False,
    ) -> list[Anomaly]:
        return await self._select(
            Anomaly,
            f"""
            SELECT {_ANOMALY_COLUMNS} FROM {ANOMALIES}
            WHERE (CAST(:stacker AS int) IS NULL OR stacker = :stacker)
              AND (CAST(:tags AS text[]) IS NULL OR tag = ANY(CAST(:tags AS text[])))
              AND {_OVERLAP}
            ORDER BY started_at {"ASC" if oldest_first else "DESC"}, id
            LIMIT :limit
            """,
            {"stacker": stacker, "tags": tags, "start": start, "end": end, "limit": limit},
        )

    async def latest_stop_start(self, stacker: int) -> datetime | None:
        async with self._engine.connect() as conn:
            return (
                await conn.execute(
                    text(f"SELECT max(started_at) FROM {STOPS} WHERE stacker = :stacker"),
                    {"stacker": stacker},
                )
            ).scalar()

    async def stop_spanning(self, stacker: int, at: datetime) -> Stop | None:
        found = await self._select(
            Stop,
            # A stacker's stops do not overlap: only the newest one before `at` can span it, so
            # the index (stacker, started_at) answers this without a scan of the older ones.
            f"""
            SELECT {_STOP_COLUMNS} FROM (
                SELECT {_STOP_COLUMNS} FROM {STOPS}
                WHERE stacker = :stacker AND started_at < :at
                ORDER BY started_at DESC
                LIMIT 1
            ) AS latest
            WHERE ended_at IS NULL OR ended_at > :at
            """,
            {"stacker": stacker, "at": at},
        )
        return found[0] if found else None

    async def dismiss(
        self, id: UUID, by_name: str, by_sub: str, reason: str, at: datetime
    ) -> Incident:
        async with self._engine.begin() as conn:
            row = (
                await conn.execute(
                    _DISMISS,
                    {"id": id, "by_name": by_name, "by_sub": by_sub, "reason": reason, "at": at},
                )
            ).first()
            if row is None:
                exists = (
                    await conn.execute(
                        text(f"SELECT 1 FROM {INCIDENTS} WHERE id = :id"), {"id": id}
                    )
                ).first()
                raise AlreadyDismissed(str(id)) if exists else IncidentNotFound(str(id))
        return Incident(**row._mapping)

    async def delete_derived(self, stacker: int, start: datetime, end: datetime) -> DeleteCounts:
        return await self._delete(
            "stacker = :stacker AND started_at >= :start AND started_at < :end",
            {"stacker": stacker, "start": start, "end": end},
        )

    async def purge_before(self, cutoff: datetime) -> DeleteCounts:
        return await self._delete("started_at < :cutoff", {"cutoff": cutoff})

    async def _delete(self, where: str, params: dict[str, Any]) -> DeleteCounts:
        async with self._engine.begin() as conn:
            counts = [
                (await conn.execute(text(f"DELETE FROM {table} WHERE {where}"), params)).rowcount
                for table in (STOPS, INCIDENTS, ANOMALIES)
            ]
        return DeleteCounts(*counts)

    async def _select(self, model: type[M], sql: str, params: dict[str, Any]) -> list[M]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(text(sql), params)
            return [model(**r._mapping) for r in rows]
