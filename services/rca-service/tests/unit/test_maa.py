import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from rca.connectors.maa import MaaParser, parse_equipment
from rca.core.clock import SourceClock
from rca.core.models import AlarmEvent, ModeEvent, TagBatch
from rca.core.template import Scope, load_template
from rca.detect.state import StateTracker

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "config" / "stacker.yaml"
FIXTURE = ROOT / "tests" / "fixtures" / "maa_stacker7.jsonl"

LINES = FIXTURE.read_bytes().splitlines()
(
    L_DEDUP,
    L_NO_NAME,
    L_PACKML_2,
    L_PACKML_6,
    L_STACKER_8,
    L_ALARM_ACTIVE,
    L_ALARM_RESET,
    L_MES_ANSWER,
    L_MODE,
    L_TYPE_58,
    L_SKEW,
    L_FINAL_SEAL,
) = LINES


def _ms(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1000, tz=UTC)


@pytest.fixture
def parser() -> MaaParser:
    return MaaParser(
        load_template(TEMPLATE),
        overview_scope=Scope.parse("stacking:*"),
        rca_scope=Scope.parse("stacking:7"),
        source="mqtt",
    )


def _only_batch(parser: MaaParser, line: bytes) -> TagBatch:
    result = parser.parse(line)
    assert result.skipped is None
    assert len(result.events) == 1
    batch = result.events[0]
    assert isinstance(batch, TagBatch)
    return batch


def test_fixture_has_twelve_lines():
    assert len(LINES) == 12


def test_parse_equipment():
    eq = parse_equipment("de.sz.cp:1.stacking:7.continuous-data")
    assert eq is not None
    assert (eq.site, eq.area, eq.machine_type, eq.number, eq.unit) == (
        "de.sz",
        "cp",
        "stacking",
        7,
        "continuous-data",
    )


@pytest.mark.parametrize(
    "source_id", ["de.sz.fa:1.final-seal:1.machine", "mes", "", "de.sz.cp:1.stacking:x.machine"]
)
def test_parse_equipment_rejects(source_id):
    assert parse_equipment(source_id) is None


def test_type46_to_tagbatch(parser):
    batch = _only_batch(parser, L_DEDUP)
    tension = next(p for p in batch.items if p.tag == "e_stacking_separator_tension")
    assert tension.asset_path == "de.sz/cp/stacking/7/E"
    assert tension.source == "mqtt"
    assert tension.value == 3.13
    assert tension.quality == "good"
    assert tension.clock_skew is False
    assert tension.timestamp == _ms(1795090971685)
    assert tension.gateway_ts == _ms(1795090972282)
    cuts = next(p for p in batch.items if p.tag == "anode_cut_count")
    assert cuts.asset_path == "de.sz/cp/stacking/7/A"
    assert cuts.raw_key == "deprecated_anode_cut_count"
    assert cuts.value == 1387542


def test_timestamps_are_utc(parser):
    batch = _only_batch(parser, L_DEDUP)
    for p in batch.items:
        assert p.timestamp.tzinfo == UTC
        assert p.gateway_ts.tzinfo == UTC


def test_deprecated_alias_dedup(parser):
    batch = _only_batch(parser, L_DEDUP)
    points = [p for p in batch.items if p.tag == "e_stacking_separator_tension"]
    assert len(points) == 1
    assert points[0].raw_key == "e_stacking_separator_tension"


def test_dedup_keeps_deprecated_when_alone(parser):
    line = json.dumps(
        {
            "meta": json.loads(L_DEDUP)["meta"],
            "data": {
                "deprecated_e_stacking_separator_tension": [
                    {"value": 1.0, "orig_ts": 1795090971685},
                    {"value": 2.0, "orig_ts": 1795090971785},
                ]
            },
        }
    ).encode()
    batch = _only_batch(parser, line)
    assert [(p.tag, p.value) for p in batch.items] == [
        ("e_stacking_separator_tension", 1.0),
        ("e_stacking_separator_tension", 2.0),
    ]


def test_point_without_name(parser):
    batch = _only_batch(parser, L_NO_NAME)
    speed = next(p for p in batch.items if p.tag == "d_stacking_separator_speed")
    assert speed.value == 412.5
    assert speed.asset_path == "de.sz/cp/stacking/7/D"


def test_packml_state_change(parser):
    first = _only_batch(parser, L_PACKML_2)
    second = _only_batch(parser, L_PACKML_6)
    states = [p for b in (first, second) for p in b.items if p.tag == "machine_packml_state"]
    assert [p.value for p in states] == [2, 6]
    assert states[0].timestamp < states[1].timestamp
    assert {p.tag for p in first.items} == {"machine_packml_state", "machine_packml_mode"}


def test_clock_skew_marks_uncertain(parser):
    batch = _only_batch(parser, L_SKEW)
    p = batch.items[0]
    assert p.quality == "uncertain"
    assert p.clock_skew
    assert p.timestamp == p.gateway_ts == _ms(1795091030000)


def test_skew_boundary_is_inclusive(parser):
    meta = json.loads(L_DEDUP)["meta"]

    def run(delta_ms: int):
        data = {
            "e_stacking_separator_tension": [
                {"value": 1.0, "orig_ts": meta["gateway_ts"] + delta_ms}
            ]
        }
        return _only_batch(parser, json.dumps({"meta": meta, "data": data}).encode()).items[0]

    assert run(300_000).quality == "good"
    assert run(-300_000).quality == "good"
    assert run(300_001).clock_skew
    assert run(-300_001).clock_skew
    late = run(-400_000)  # tag points never get the longer allowance alarms have
    assert late.clock_skew and late.timestamp == late.gateway_ts


def test_out_of_rca_scope_keeps_only_state_tags(parser):
    batch8 = _only_batch(parser, L_STACKER_8)
    assert {p.tag for p in batch8.items} == {"machine_packml_state"}
    assert batch8.items[0].asset_path == "de.sz/cp/stacking/8/M"


def test_out_of_rca_scope_keeps_counters(parser):
    payload = json.loads(L_STACKER_8)
    payload["data"] = {
        "deprecated_anode_cut_count": [{"value": 5, "orig_ts": 1795090972100}],
        "e_stacking_separator_tension": [{"value": 2.0, "orig_ts": 1795090972100}],
    }
    batch = _only_batch(parser, json.dumps(payload).encode())
    assert {p.tag for p in batch.items} == {"anode_cut_count"}


def test_out_of_rca_scope_without_state_tags_is_skipped(parser):
    payload = json.loads(L_STACKER_8)
    payload["data"] = {"e_stacking_separator_tension": [{"value": 2.0, "orig_ts": 1795090972100}]}
    result = parser.parse(json.dumps(payload).encode())
    assert result.events == []
    assert result.skipped == "out_of_scope"
    assert parser.stats["out_of_scope"] == 1


def test_stacker_outside_overview_scope_is_skipped():
    p = MaaParser(
        load_template(TEMPLATE),
        overview_scope=Scope.parse("stacking:1,2"),
        rca_scope=Scope.parse("stacking:1"),
        source="mqtt",
    )
    for line in (L_STACKER_8, L_ALARM_ACTIVE, L_MODE):
        assert p.parse(line).skipped == "out_of_scope"
    assert p.stats["out_of_scope"] == 3


def test_alarm_and_mode(parser):
    active = parser.parse(L_ALARM_ACTIVE).events[0]
    assert isinstance(active, AlarmEvent)
    assert active.station == "E"
    assert active.stacker == 7
    assert active.state == "active"
    assert active.alert_number == 51176
    assert active.alert_type == "alarm"
    assert active.asset_path == "de.sz/cp/stacking/7/E"
    assert active.event_id == "1795090975050"
    assert active.source == "mqtt"
    assert active.timestamp == datetime(2026, 11, 19, 12, 22, 52, tzinfo=UTC)
    assert active.timestamp.tzinfo == UTC

    reset = parser.parse(L_ALARM_RESET).events[0]
    assert isinstance(reset, AlarmEvent)
    assert reset.state == "reset"

    mode = parser.parse(L_MODE).events[0]
    assert isinstance(mode, ModeEvent)
    assert (mode.mode, mode.state, mode.stacker) == ("manual", "activated", 7)
    assert mode.timestamp == _ms(1795091010000)
    assert mode.asset_path == "de.sz/cp/stacking/7/M"


def test_alarm_timestamp_with_offset_is_converted_to_utc(parser):
    payload = json.loads(L_ALARM_ACTIVE)
    payload["data"]["alert_timestamp"] = "2026-11-19T13:22:52+01:00"
    event = parser.parse(json.dumps(payload).encode()).events[0]
    assert event.timestamp == datetime(2026, 11, 19, 12, 22, 52, tzinfo=UTC)
    assert event.timestamp.utcoffset() == timedelta(0)


def test_alarm_with_unparsable_timestamp_uses_gateway_ts(parser):
    payload = json.loads(L_ALARM_ACTIVE)
    payload["data"]["alert_timestamp"] = "not a time"
    event = parser.parse(json.dumps(payload).encode()).events[0]
    assert event.timestamp == _ms(1795090975100)


def test_source_is_stamped_on_every_event():
    p = MaaParser(
        load_template(TEMPLATE),
        overview_scope=Scope.parse("stacking:*"),
        rca_scope=Scope.parse("stacking:7"),
        source="replay",
    )
    events = [e for line in (L_DEDUP, L_ALARM_ACTIVE, L_MODE) for e in p.parse(line).events]
    assert len(events) == 3
    assert {pt.source for pt in events[0].items} == {"replay"}
    assert {e.source for e in events[1:]} == {"replay"}


@pytest.mark.parametrize(
    "entry", [{"value": 3.5}, {"value": 3.5, "orig_ts": None}, {"value": 3.5, "orig_ts": "x"}]
)
def test_missing_orig_ts_falls_back_to_gateway_ts(parser, entry):
    payload = json.loads(L_DEDUP)
    payload["data"] = {"e_stacking_separator_tension": [entry]}
    batch = _only_batch(parser, json.dumps(payload).encode())
    assert len(batch.items) == 1
    p = batch.items[0]
    assert p.value == 3.5
    assert p.timestamp == p.gateway_ts == _ms(1795090972282)
    assert p.quality == "uncertain"
    assert p.clock_skew is False


def test_bad_points_are_dropped(parser):
    payload = json.loads(L_DEDUP)
    payload["data"] = {
        "e_stacking_separator_tension": [
            {"value": None, "orig_ts": 1795090971685},
            {"orig_ts": 1795090971686},
            {"value": 1.5, "orig_ts": 1795090971687},
        ],
        "e_stacking_state_text": [{"value": "ok", "orig_ts": 1795090971685}],
        "e_stacking_flag": [{"value": True, "orig_ts": 1795090971685}],
    }
    batch = _only_batch(parser, json.dumps(payload).encode())
    by_tag = {p.tag: p.value for p in batch.items}
    assert by_tag["e_stacking_separator_tension"] == 1.5
    assert by_tag["e_stacking_state_text"] == "ok"
    assert by_tag["e_stacking_flag"] is True
    assert len(batch.items) == 3


def test_message_without_any_valid_point_is_bad_body(parser):
    payload = json.loads(L_DEDUP)
    payload["data"] = {"e_stacking_separator_tension": [{"value": None, "orig_ts": 1}]}
    result = parser.parse(json.dumps(payload).encode())
    assert result.events == []
    assert result.skipped == "bad_body"


MES_ANSWER = L_MES_ANSWER
TYPE58 = L_TYPE_58
FINAL_SEAL = L_FINAL_SEAL


@pytest.mark.parametrize(
    "payload,reason",
    [
        (b"{", "not_json"),
        (b"\xff\xfe", "not_json"),
        (b"[" * 200_000, "not_json"),
        (b"x" * 1_048_577, "too_large"),
        (b'{"data":{}}', "no_meta"),
        (b"[]", "no_meta"),
        (b'{"meta":"x","data":{}}', "no_meta"),
        (MES_ANSWER, "mes_answer"),
        (TYPE58, "unsupported_type"),
        (FINAL_SEAL, "not_stacking"),
        (
            b'{"meta":{"source_id":"de.sz.cp:1.stacking:7.machine","interface_class_id":0,'
            b'"payload_type_id":33,"gateway_ts":1795090975100,"event_id":"1"},"data":{}}',
            "bad_body",
        ),
        (
            b'{"meta":{"source_id":"de.sz.cp:1.stacking:7.continuous-data","interface_class_id":0,'
            b'"payload_type_id":46,"gateway_ts":"soon","event_id":"1"},"data":{}}',
            "bad_body",
        ),
    ],
)
def test_parse_rejects(parser, payload, reason):
    r = parser.parse(payload)
    assert r.events == [] and r.skipped == reason
    assert parser.stats[reason] == 1


def test_parser_keeps_working_after_garbage(parser):
    parser.parse(b"{")
    parser.parse(MES_ANSWER)
    assert parser.parse(L_DEDUP).events
    assert parser.stats["not_json"] == 1
    assert parser.stats["mes_answer"] == 1


@pytest.mark.parametrize(
    ("stamp", "expect_gateway"),
    [
        ("2026-11-19T12:22:55.100Z", False),  # equal to the gateway time
        ("2026-11-19T12:12:55.100Z", False),  # 600 s late: the activation time is kept
        ("2026-11-19T12:02:55.100Z", False),  # exactly 1200 s late: still trusted
        ("2026-11-19T12:02:55.099Z", True),
        ("2026-11-19T11:57:55.100Z", True),  # 1500 s late
        ("2026-11-19T12:27:55.100Z", False),  # exactly 300 s ahead: still trusted
        ("2026-11-19T12:27:55.101Z", True),
        ("2026-11-19T12:29:35.100Z", True),  # 400 s ahead
        ("2027-01-01T00:00:00Z", True),
        ("1970-01-01T00:00:00Z", True),
        ("2026-11-19T12:22:55", False),  # naive stamps are read as UTC
    ],
)
def test_alarm_timestamp_follows_the_late_alarm_rule(parser, stamp, expect_gateway):
    payload = json.loads(L_ALARM_ACTIVE)
    gateway = _ms(payload["meta"]["gateway_ts"])
    payload["data"]["alert_timestamp"] = stamp
    event = parser.parse(json.dumps(payload).encode()).events[0]
    if expect_gateway:
        assert event.timestamp == gateway
    else:
        assert event.timestamp == datetime.fromisoformat(stamp.replace("Z", "+00:00")).replace(
            tzinfo=UTC
        )


def test_a_future_stamped_alarm_does_not_move_the_replay_clock_or_last_seen(parser):
    payload = json.loads(L_ALARM_ACTIVE)
    gateway = _ms(payload["meta"]["gateway_ts"])
    payload["data"]["alert_timestamp"] = "2099-01-01T00:00:00Z"
    event = parser.parse(json.dumps(payload).encode()).events[0]
    clock = SourceClock("replay")
    tracker = StateTracker(parser.template, 300, clock)
    tracker.apply(event)
    assert clock.now() == gateway
    assert tracker.snapshot()[6].last_seen == gateway
