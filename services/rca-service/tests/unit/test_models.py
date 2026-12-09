import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError
from tests.fixtures import builders
from tests.fixtures.builders import anomaly, incident

from rca.core.models import (
    AlarmEvent,
    AnomalyEvent,
    BusEvent,
    BusMessage,
    HeartbeatEvent,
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


def test_heartbeat_is_live_unless_it_says_otherwise():
    old_payload = '{"kind":"heartbeat","sent_at":"2026-11-19T12:00:00Z"}'
    assert TypeAdapter(BusMessage).validate_json(old_payload).live is True
    restored = TypeAdapter(BusMessage).validate_json(
        HeartbeatEvent(sent_at=TS, live=False).model_dump_json()
    )
    assert restored.live is False


def test_derived_kinds_are_not_raw_bus_events():
    payload = HeartbeatEvent(sent_at=TS).model_dump_json()
    with pytest.raises(ValidationError):
        TypeAdapter(BusEvent).validate_json(payload)


def test_incident_rejects_unknown_status():
    with pytest.raises(ValidationError):
        incident(status="closed")


def test_bus_message_json_is_unchanged():
    """The MQTT bus format is snake_case and stays so: `tests/fixtures/bus_messages.json` was
    written before the API moved to camelCase aliases (Task 17), and rca-detect and rca-ingest
    must keep reading each other's messages. Only the API boundary dumps by alias."""
    golden = json.loads((Path(__file__).parents[1] / "fixtures" / "bus_messages.json").read_text())
    events = {
        "tags": builders.batch(builders.point("tag_a", 1.5, builders.T0)),
        "alarm": builders.alarm(10, builders.T0, event_id="e1"),
        "mode": builders.mode("manual", builders.T0),
        "incident": IncidentEvent(asset_path="de.sz/cp/stacking/7", item=incident()),
        "anomaly": AnomalyEvent(item=anomaly()),
        "heartbeat": HeartbeatEvent(sent_at=builders.T0),
    }
    assert events.keys() == golden.keys()
    for name, event in events.items():
        assert event.model_dump_json() == golden[name], name
        assert TypeAdapter(BusMessage).validate_json(golden[name]) == event, name
