from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import TypeAdapter, ValidationError

from rca.core.models import (
    AlarmEvent,
    Anomaly,
    AnomalyEvent,
    BusEvent,
    BusMessage,
    HeartbeatEvent,
    Incident,
    IncidentEvent,
    ModeEvent,
    StackerState,
    TagBatch,
    TagPoint,
    anomaly_id,
    derived_source,
    incident_id,
    stop_id,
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


def incident(**over) -> Incident:
    fields = {
        "id": incident_id(7, TS),
        "stacker": 7,
        "title": "Stop on stacker 7",
        "started_at": TS,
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
        id=anomaly_id(7, "c_stacking_separator_tension", "zscore", TS),
        stacker=7,
        asset_path="de.sz/cp/stacking/7/C",
        tag="c_stacking_separator_tension",
        detector="zscore",
        started_at=TS,
        peak=18.5,
        score=5.2,
        direction="high",
        source="live",
    )


def test_incident_id_is_stable_across_timezones():
    a = incident_id(7, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    b = incident_id(7, datetime(2026, 11, 19, 13, 0, tzinfo=timezone(timedelta(hours=1))))
    assert a == b and a != stop_id(7, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))


def test_ids_depend_on_every_key_part():
    assert incident_id(7, TS) != incident_id(8, TS)
    assert incident_id(7, TS) != incident_id(7, TS + timedelta(seconds=1))
    assert anomaly_id(7, "a", "zscore", TS) != anomaly_id(7, "a", "ewma", TS)
    assert anomaly_id(7, "a", "zscore", TS) != anomaly_id(7, "b", "zscore", TS)


def test_derived_source_maps_everything_but_replay_to_live():
    assert derived_source("replay") == "replay"
    assert derived_source("mqtt") == "live"
    assert derived_source("opcua") == "live"


@pytest.mark.parametrize(
    "event",
    [
        IncidentEvent(asset_path="de.sz/cp/stacking/7", item=incident()),
        AnomalyEvent(item=anomaly()),
        HeartbeatEvent(sent_at=TS),
        alarm(),
        TagBatch(items=[point()]),
    ],
)
def test_bus_message_roundtrip_derived(event):
    restored = TypeAdapter(BusMessage).validate_json(event.model_dump_json())
    assert restored == event
    assert type(restored) is type(event)


def test_derived_kinds_are_not_raw_bus_events():
    payload = HeartbeatEvent(sent_at=TS).model_dump_json()
    with pytest.raises(ValidationError):
        TypeAdapter(BusEvent).validate_json(payload)


def test_incident_rejects_unknown_status():
    with pytest.raises(ValidationError):
        incident(status="closed")
