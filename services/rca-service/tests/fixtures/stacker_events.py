"""Builders for the state tracker and stop detector tests: PackML/counter points, alarms, modes."""

from datetime import UTC, datetime, timedelta

from rca.core.models import AlarmEvent, ModeEvent, TagBatch, TagPoint

T0 = datetime(2026, 5, 4, 8, 0, 0, tzinfo=UTC)


def asset(stacker: int = 7) -> str:
    return f"de.sz/cp/stacking/{stacker}/M"


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def point(tag: str, value: float | str, ts: datetime, stacker: int = 7) -> TagPoint:
    return TagPoint(
        asset_path=asset(stacker),
        tag=tag,
        value=value,
        unit=None,
        quality="good",
        timestamp=ts,
        gateway_ts=ts,
        source="replay",
        raw_key=tag,
    )


def batch(*points: TagPoint) -> TagBatch:
    return TagBatch(items=list(points))


def alarm(
    number: int,
    ts: datetime,
    state: str = "active",
    alert_type: str = "alarm",
    text: str | None = None,
    stacker: int = 7,
) -> AlarmEvent:
    return AlarmEvent(
        asset_path=asset(stacker),
        stacker=stacker,
        station="M",
        alert_number=number,
        alert_type=alert_type,
        text=text or f"alarm {number}",
        state=state,
        timestamp=ts,
        event_id=f"{stacker}-{number}-{ts.isoformat()}-{state}",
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
