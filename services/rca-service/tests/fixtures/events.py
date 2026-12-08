from datetime import UTC, datetime

from rca.core.models import (
    AlarmEvent,
    Anomaly,
    Incident,
    TagBatch,
    TagPoint,
    anomaly_id,
    incident_id,
)

# Replay-style data: 18 days before the "wall clock" of any realistic test run.
T0 = datetime(2026, 11, 19, 12, 0, 0, tzinfo=UTC)


def point(
    stacker: int, station: str, tag: str, value: float | str, ts: datetime, sub: str = ""
) -> TagPoint:
    path = f"de.sz/cp/stacking/{stacker}/{station}" + (f"/{sub}" if sub else "")
    return TagPoint(
        asset_path=path,
        tag=tag,
        value=value,
        unit=None,
        quality="good",
        timestamp=ts,
        gateway_ts=ts,
        source="replay",
        raw_key=tag,
    )


def tags(*points: TagPoint) -> TagBatch:
    return TagBatch(items=list(points))


def alarm(
    number: int,
    ts: datetime,
    stacker: int = 7,
    state: str = "active",
    station: str = "E",
    alert_type: str = "alarm",
) -> AlarmEvent:
    return AlarmEvent(
        asset_path=f"de.sz/cp/stacking/{stacker}/{station}",
        stacker=stacker,
        station=station,
        alert_number=number,
        alert_type=alert_type,
        text=f"alert {number}",
        state=state,
        timestamp=ts,
        event_id=f"evt-{stacker}-{number}-{ts.timestamp():.0f}-{state}",
        source="replay",
    )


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
