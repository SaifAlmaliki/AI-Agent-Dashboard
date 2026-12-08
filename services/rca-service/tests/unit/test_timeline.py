from datetime import timedelta

from tests.fixtures.events import T0 as START
from tests.fixtures.events import alarm, anomaly, incident, point

from rca.core.models import AlarmEvent, ModeEvent, Stop, stop_id
from rca.detect.timeline import build_timeline

END = START + timedelta(seconds=45)
NOW = END + timedelta(hours=1)
STATE = "machine_packml_state"
IGNORED_TEXT = "Duplex detection not enabled"


def _stop() -> Stop:
    return Stop(
        id=stop_id(7, START),
        stacker=7,
        started_at=START,
        ended_at=END,
        duration_s=45.0,
        packml_state=2,
        packml_mode=1,
        first_alarm="alert 10",
        source="replay",
    )


def _alarm(number: int, seconds: int, text: str | None = None, **over) -> AlarmEvent:
    event = alarm(number, START + timedelta(seconds=seconds), **over)
    return event if text is None else event.model_copy(update={"text": text})


def _mode(mode: str, seconds: int, asset_path: str = "de.sz/cp/stacking/7/C") -> ModeEvent:
    return ModeEvent(
        asset_path=asset_path,
        stacker=7,
        mode=mode,
        state="activated",
        timestamp=START + timedelta(seconds=seconds),
        source="replay",
    )


def _build(template, *, ended_at=END, alarms=(), show_ignored=False, show_info=False):
    return build_timeline(
        incident(ended_at=ended_at),
        [_stop()],
        [anomaly()],
        [],
        [_mode("Manual", 5)],
        list(alarms),
        template,
        NOW,
        show_ignored=show_ignored,
        show_info=show_info,
    )


def test_timeline_window_and_hidden_items(template):
    alarms = [
        _alarm(10, -5),
        _alarm(20, -4, alert_type="info"),
        _alarm(30, -3, text=IGNORED_TEXT),
    ]

    start, end, items = _build(template, alarms=alarms)
    assert (start, end) == (START - timedelta(minutes=10), END + timedelta(minutes=2))
    assert [i.code for i in items if i.kind == "alarm"] == [10]

    _, _, with_info = _build(template, alarms=alarms, show_info=True)
    assert [i.code for i in with_info if i.kind == "alarm"] == [10, 20]

    _, _, with_ignored = _build(template, alarms=alarms, show_ignored=True)
    shown = [i for i in with_ignored if i.kind == "alarm"]
    assert [(i.code, i.ignored) for i in shown] == [(10, False), (30, True)]


def test_an_open_incident_runs_to_now_plus_two_minutes(template):
    start, end, _ = _build(template, ended_at=None)
    assert (start, end) == (START - timedelta(minutes=10), NOW + timedelta(minutes=2))


def test_timeline_packml_transitions_only(template):
    packml = [
        point(7, "M", STATE, value, START + timedelta(seconds=s))
        for value, s in [(6, -30), (6, -20), (2, 0), (2, 10), (6, 45)]
    ]

    _, end, items = build_timeline(
        incident(ended_at=END),
        [],
        [],
        packml,
        [],
        [],
        template,
        NOW,
        show_ignored=False,
        show_info=False,
    )

    states = [i for i in items if i.kind == "packml"]
    assert [i.code for i in states] == [6, 2, 6]
    assert [i.until for i in states] == [START, START + timedelta(seconds=45), end]
    assert {i.station for i in states} == {"M"}


def test_items_carry_their_station_label_and_state_and_come_sorted(template):
    _, _, items = _build(template, alarms=[_alarm(10, 20, state="reset"), _alarm(10, -5)])

    assert [i.at for i in items] == sorted(i.at for i in items)
    by_kind = {i.kind: i for i in items}
    assert by_kind["mode"].station == "C" and by_kind["mode"].label == "Manual activated"
    assert by_kind["anomaly"].station == "C"
    assert by_kind["anomaly"].tag == "c_stacking_separator_tension"
    assert by_kind["stop"].station == "M" and by_kind["stop"].until == END
    assert [(i.alarm_state, i.alert_type) for i in items if i.kind == "alarm"] == [
        ("active", "alarm"),
        ("reset", "alarm"),
    ]


def test_a_mode_on_the_stacker_path_itself_belongs_to_the_machine_station(template):
    _, _, items = build_timeline(
        incident(ended_at=END),
        [],
        [],
        [],
        [_mode("Manual", 5, "de.sz/cp/stacking/7")],
        [],
        template,
        NOW,
        show_ignored=False,
        show_info=False,
    )

    assert [i.station for i in items] == ["M"]
