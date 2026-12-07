from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from rca.core.models import (
    AlarmEvent,
    BusEvent,
    ModeEvent,
    StackerState,
    TagBatch,
    TagPoint,
)

TS = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)


def alarm() -> AlarmEvent:
    return AlarmEvent(
        asset_path="de.sz.cp:1.stacking:7.machine",
        stacker=7,
        station="E",
        alert_number=61,
        alert_type="alarm",
        text="Alarm/E-stacking_No.1 separator unwinding correction motor limit alarm",
        state="active",
        timestamp=TS,
        event_id="abc123",
        source="mqtt",
    )


def point() -> TagPoint:
    return TagPoint(
        asset_path="de.sz.cp:1.stacking:7.continuous-data",
        tag="c_stacking_separator_tension",
        value=12.5,
        unit=None,
        quality="good",
        timestamp=TS,
        gateway_ts=TS,
        source="replay",
        raw_key="deprecated_c_stacking_separator_tension",
    )


@pytest.mark.parametrize(
    "event",
    [
        alarm(),
        ModeEvent(
            asset_path="de.sz.cp:1.stacking:7.machine",
            stacker=7,
            mode="automatic",
            state="activated",
            timestamp=TS,
            source="mqtt",
        ),
        TagBatch(items=[point()]),
    ],
)
def test_bus_event_roundtrip(event):
    restored = TypeAdapter(BusEvent).validate_json(event.model_dump_json())
    assert restored == event
    assert type(restored) is type(event)


def test_kind_discriminates_events():
    assert alarm().kind == "alarm"
    assert TagBatch(items=[]).kind == "tags"


def test_models_are_frozen():
    with pytest.raises(ValidationError):
        alarm().stacker = 8


def test_clock_skew_defaults_false():
    assert point().clock_skew is False


def test_naive_timestamp_rejected():
    with pytest.raises(ValidationError):
        TagPoint(**{**point().model_dump(), "timestamp": datetime(2026, 11, 19, 12, 0)})


def test_unknown_kind_rejected():
    with pytest.raises(ValidationError):
        TypeAdapter(BusEvent).validate_python({"kind": "nope"})


def test_stacker_state_allows_unconfirmed_without_data():
    s = StackerState(
        stacker=3,
        status="unconfirmed",
        since=None,
        packml_state=None,
        packml_mode=None,
        active_alarms=0,
        top_alarm=None,
        last_seen=None,
    )
    assert s.status == "unconfirmed"
