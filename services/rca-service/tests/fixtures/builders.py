"""The one set of event and row builders the tests share, on one epoch.

`T0` is a moment of the replayed plant day (19 Nov 2026), far enough before any test run's
wall clock to behave like replay data. `at(seconds)` is `T0` plus an offset. Tag points and alarms
default to stacker 7, station M.
"""

import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.models import (
    AlarmEvent,
    Anomaly,
    BusEvent,
    Incident,
    ModeEvent,
    TagBatch,
    TagPoint,
    anomaly_id,
    incident_id,
)
from rca.db.app_tables import agent_schedules, agent_tasks, agents, dashboards, widgets

T0 = datetime(2026, 11, 19, 12, 0, 0, tzinfo=UTC)
STATE = "machine_packml_state"
TENSION = "e_stacking_separator_tension"


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def asset(stacker: int = 7, station: str = "M", sub: str = "") -> str:
    return f"de.sz/cp/stacking/{stacker}/{station}" + (f"/{sub}" if sub else "")


def point_on(
    asset_path: str, tag: str, value: float | str, ts: datetime, unit: str | None = None
) -> TagPoint:
    return TagPoint(
        asset_path=asset_path,
        tag=tag,
        value=value,
        unit=unit,
        quality="good",
        timestamp=ts,
        gateway_ts=ts,
        source="replay",
        raw_key=tag,
    )


def point(
    tag: str,
    value: float | str,
    ts: datetime,
    stacker: int = 7,
    station: str = "M",
    sub: str = "",
) -> TagPoint:
    return point_on(asset(stacker, station, sub), tag, value, ts)


def batch(*points: TagPoint) -> TagBatch:
    return TagBatch(items=list(points))


def alarm(
    number: int,
    ts: datetime,
    state: str = "active",
    alert_type: str = "alarm",
    text: str | None = None,
    stacker: int = 7,
    event_id: str | None = None,
    station: str = "M",
) -> AlarmEvent:
    return AlarmEvent(
        asset_path=asset(stacker, station),
        stacker=stacker,
        station=station,
        alert_number=number,
        alert_type=alert_type,
        text=text or f"alarm {number}",
        state=state,
        timestamp=ts,
        event_id=event_id or f"{stacker}-{number}-{ts.isoformat()}-{state}",
        source="replay",
    )


def mode(name: str, ts: datetime, state: str = "activated", stacker: int = 7) -> ModeEvent:
    return ModeEvent(
        asset_path=asset(stacker),
        stacker=stacker,
        mode=name,
        state=state,
        timestamp=ts,
        source="replay",
    )


def packml(state: int, seconds: float, stacker: int = 7) -> TagBatch:
    return batch(point(STATE, state, at(seconds), stacker))


def incident(**over) -> Incident:
    fields = {
        "id": incident_id(7, T0),
        "stacker": 7,
        "title": "Stop on stacker 7",
        "started_at": T0,
        "ended_at": None,
        "downtime_s": 0.0,
        "stop_count": 1,
        "manual": False,
        "status": "open",
        "source": "replay",
    }
    return Incident(**{**fields, **over})


def anomaly() -> Anomaly:
    return Anomaly(
        id=anomaly_id(7, "c_stacking_separator_tension", "zscore", T0),
        stacker=7,
        asset_path="de.sz/cp/stacking/7/C",
        tag="c_stacking_separator_tension",
        detector="zscore",
        started_at=T0,
        peak=18.5,
        score=5.2,
        direction="high",
        source="live",
    )


def scripted_fault() -> list[BusEvent]:
    """Running, 70 calm tension samples, a x3 drift for 3 samples, back to normal, an alarm, a
    stop at 0 that restarts at 45."""
    rng = random.Random(1)
    calm = [rng.gauss(10.0, 0.1) for _ in range(80)]
    events: list[BusEvent] = [packml(6, -100)]
    for i, value in enumerate(calm):
        drifted = value * 3 if 70 <= i < 73 else value
        events.append(batch(point(TENSION, drifted, at(-99 + i))))
    events += [alarm(51176, at(-5)), packml(2, 0), packml(6, 45)]
    return events


async def _insert_row(engine: AsyncEngine, table, **values) -> str:
    async with engine.begin() as conn:
        result = await conn.execute(insert(table).values(**values).returning(table.c.id))
        return str(result.scalar_one())


async def seed_agent(engine: AsyncEngine, owner_id: str, name: str = "Ada") -> str:
    return await _insert_row(
        engine, agents, user_id=owner_id, name=name, avatar="bot", color="red", instructions=None
    )


async def seed_dashboard(engine: AsyncEngine, owner_id: str, **over) -> str:
    values = {
        "user_id": owner_id,
        "name": "Seeded",
        "icon": "bot",
        "color": "red",
        "template": "blank",
        **over,
    }
    return await _insert_row(engine, dashboards, **values)


async def seed_widget(engine: AsyncEngine, owner_id: str, agent_id: str, **over) -> str:
    """An active widget with an update task; `over` replaces any column."""
    values = {
        "user_id": owner_id,
        "agent_id": agent_id,
        "status": "active",
        "title": "Sales",
        "data": {"headline": {"value": "1"}},
        "design": {"name": "Plain", "form": "headline"},
        "refresh_brief": "Read today's sales.",
        **over,
    }
    return await _insert_row(engine, widgets, **values)


async def seed_schedule(engine: AsyncEngine, owner_id: str, agent_id: str, **over) -> str:
    values = {
        "user_id": owner_id,
        "agent_id": agent_id,
        "status": "active",
        "title": "Morning report",
        "brief": "Summarise the news.",
        "rule": {"kind": "daily", "times": ["08:00"]},
        **over,
    }
    return await _insert_row(engine, agent_schedules, **values)


async def seed_task(engine: AsyncEngine, owner_id: str, agent_id: str, **over) -> str:
    """A queued chat task; `over` replaces any column (`created_at`, `status`, `source`, ...)."""
    values = {
        "user_id": owner_id,
        "agent_id": agent_id,
        "title": "Crawl prices",
        "prompt": "Find every price.",
        **over,
    }
    return await _insert_row(engine, agent_tasks, **values)
