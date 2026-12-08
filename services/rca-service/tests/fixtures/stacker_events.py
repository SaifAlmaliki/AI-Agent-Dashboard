"""Builders for the state tracker and stop detector tests: PackML/counter points, alarms, modes."""

import random
from datetime import UTC, datetime, timedelta

from rca.core.models import AlarmEvent, BusEvent, ModeEvent, TagBatch, TagPoint

T0 = datetime(2026, 5, 4, 8, 0, 0, tzinfo=UTC)
STATE = "machine_packml_state"
TENSION = "e_stacking_separator_tension"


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
    event_id: str | None = None,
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
