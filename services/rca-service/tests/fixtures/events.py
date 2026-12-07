from datetime import UTC, datetime

from rca.core.models import AlarmEvent, TagBatch, TagPoint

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
