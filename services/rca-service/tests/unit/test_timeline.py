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


def _packml(*changes: tuple[int, float]):
    return [
        point(7, "M", STATE, value, START + timedelta(seconds=seconds))
        for value, seconds in changes
    ]


def _packml_timeline(template, points, before=None):
    return build_timeline(
        incident(ended_at=END),
        [],
        [],
        points,
        [],
        [],
        template,
        NOW,
        show_ignored=False,
        show_info=False,
        packml_before=before,
    )


def test_the_state_from_before_the_window_opens_the_packml_lane(template):
    before = _packml((6, -3600))[0]

    start, end, items = _packml_timeline(template, _packml((6, -30), (2, 0), (6, 45)), before)

    states = [i for i in items if i.kind == "packml"]
    assert [(i.at, i.code) for i in states] == [
        (start, 6),
        (START, 2),
        (START + timedelta(seconds=45), 6),
    ]
    assert states[0].until == START and states[-1].until == end


def test_the_state_from_before_the_window_lasts_the_whole_window_without_changes(template):
    start, end, items = _packml_timeline(template, [], _packml((6, -3600))[0])

    [state] = items
    assert (state.at, state.until, state.code) == (start, end, 6)


def test_a_change_exactly_at_the_window_start_replaces_the_earlier_state(template):
    before = _packml((6, -3600))[0]

    start, _, items = _packml_timeline(template, _packml((2, -600)), before)

    assert [(i.at, i.code) for i in items] == [(start, 2)]


def test_no_state_before_the_window_means_the_lane_starts_at_the_first_point(template):
    _, _, items = _packml_timeline(template, _packml((6, -30)), None)

    assert [(i.at, i.code) for i in items] == [(START - timedelta(seconds=30), 6)]
