import dataclasses

import pytest
from tests.fixtures.stacker_events import alarm, at, batch, point

from rca.core.clock import SourceClock
from rca.core.models import AlarmEvent, DerivedSource, Stop, stop_id
from rca.core.template import StackerTemplate
from rca.detect.state import StateTracker
from rca.detect.stops import LATE_ALARM_WINDOW, StopChange, StopDetector
from rca.ingest.store import stacker_of

SOURCE: DerivedSource = "replay"


@pytest.fixture
def detector(template: StackerTemplate) -> StopDetector:
    return StopDetector(template)


class Rig:
    """Feeds a real tracker and the detector the way the pipeline does, one event at a time."""

    def __init__(self, tracker: StateTracker, clock: SourceClock, detector: StopDetector) -> None:
        self.tracker, self.clock, self.detector = tracker, clock, detector
        self.changes: list[StopChange] = []

    def packml(self, state: int, seconds: float, stacker: int = 7) -> list[StopChange]:
        return self.points(point("machine_packml_state", state, at(seconds), stacker))

    def points(self, *points) -> list[StopChange]:
        self.tracker.apply(batch(*points))
        return self.tick(stacker_of(points[0].asset_path))

    def mode_point(self, value: int, seconds: float) -> list[StopChange]:
        return self.points(point("machine_packml_mode", value, at(seconds)))

    def counter(self, value: float, seconds: float) -> list[StopChange]:
        return self.points(point("anode_cut_count", value, at(seconds)))

    def alarm(self, event: AlarmEvent) -> list[StopChange]:
        self.tracker.apply(event)
        changes = self.detector.alarm(event)
        self.changes += changes
        return changes

    def advance(self, seconds: float, stacker: int = 7) -> list[StopChange]:
        self.clock.observe(at(seconds))
        return self.tick(stacker)

    def tick(self, stacker: int = 7) -> list[StopChange]:
        now = self.clock.now()
        changes = self.detector.update(self.tracker.view(stacker, now), now, SOURCE)
        self.changes += changes
        return changes


@pytest.fixture
def rig(tracker: StateTracker, clock: SourceClock, detector: StopDetector) -> Rig:
    return Rig(tracker, clock, detector)


def kinds(changes: list[StopChange]) -> list[str]:
    return [c.kind for c in changes]


def last_stop(rig: Rig) -> Stop:
    return rig.changes[-1].stop


def test_real_restart_2_4_6_is_one_stop(rig: Rig):
    assert rig.packml(6, 0) == []
    started = rig.packml(2, 10)
    assert kinds(started) == ["started"]
    assert rig.packml(4, 40) == []
    ended = rig.packml(6, 55)

    assert kinds(ended) == ["ended"]
    stop = ended[0].stop
    assert (stop.started_at, stop.ended_at, stop.duration_s) == (at(10), at(55), 45)
    assert stop.short is False
    assert stop.packml_state == 2
    assert stop.source == SOURCE
    assert rig.detector.open_stop(7) is None


def test_twenty_second_blip_is_short(rig: Rig):
    rig.packml(6, -5)
    rig.packml(2, 0)
    ended = rig.packml(6, 20)
    assert ended[0].stop.short is True
    assert ended[0].stop.duration_s == 20


def test_thirty_second_stop_is_not_short(rig: Rig):
    rig.packml(2, 0)
    assert rig.packml(6, 30)[0].stop.short is False


def test_stop_while_manual(rig: Rig):
    rig.mode_point(3, -5)
    started = rig.packml(2, 0)
    stop = started[0].stop
    assert stop.manual is True
    assert stop.packml_mode == 3


def test_mode_set_mid_stop_marks_it_manual(rig: Rig):
    rig.mode_point(1, -5)
    assert rig.packml(2, 0)[0].stop.manual is False

    updated = rig.mode_point(3, 10)

    assert kinds(updated) == ["updated"]
    assert updated[0].stop.manual is True
    assert updated[0].stop.packml_mode == 1
    assert rig.mode_point(3, 12) == []
    assert rig.packml(6, 20)[0].stop.manual is True


def test_execute_in_manual_mode_still_ends_the_stop(rig: Rig):
    rig.mode_point(3, -5)
    rig.packml(2, 0)
    ended = rig.packml(6, 50)
    assert kinds(ended) == ["ended"]
    assert ended[0].stop.ended_at == at(50)


def test_stale_gap_during_stop_sets_data_gap_and_keeps_stop_open(rig: Rig):
    rig.packml(2, 0)

    updated = rig.points(point("machine_packml_state", 6, at(400), stacker=1))
    assert updated == []
    gap = rig.tick(7)

    assert kinds(gap) == ["updated"]
    assert gap[0].stop.data_gap is True
    assert gap[0].stop.ended_at is None
    assert rig.detector.open_stop(7) == gap[0].stop
    assert rig.tick(7) == []

    ended = rig.packml(6, 500)
    assert kinds(ended) == ["ended"]
    assert ended[0].stop.ended_at == at(500)
    assert ended[0].stop.data_gap is True


def test_staleness_never_starts_a_stop(rig: Rig):
    rig.packml(6, 0)
    rig.points(point("machine_packml_state", 6, at(400), stacker=1))
    assert rig.tick(7) == []
    assert rig.packml(6, 500) == []
    assert rig.changes == []


def test_counter_fallback_times(rig: Rig):
    rig.counter(10, 0)
    assert rig.advance(60) == []

    started = rig.advance(61)
    assert kinds(started) == ["started"]
    assert started[0].stop.started_at == at(60)
    assert started[0].stop.packml_state is None

    ended = rig.counter(11, 90)
    assert kinds(ended) == ["ended"]
    assert ended[0].stop.ended_at == at(90)
    assert ended[0].stop.duration_s == 30


def test_counters_do_not_end_a_stop_that_packml_started(rig: Rig):
    rig.counter(10, 0)
    rig.packml(2, 5)
    assert rig.counter(11, 20) == []
    assert rig.detector.open_stop(7) is not None


def test_first_alarm_window_and_count(rig: Rig):
    rig.alarm(alarm(1, at(-130), text="alert 1"))
    rig.alarm(alarm(2, at(-10), text="duplex detection not enabled"))
    rig.alarm(alarm(51176, at(-5), text="alert 51176"))
    rig.alarm(alarm(3, at(-3), alert_type="warning", text="a warning"))
    rig.packml(6, -20)
    started = rig.packml(2, 0)
    assert started[0].stop.first_alarm == "alert 51176"
    assert started[0].stop.alarm_count == 1

    during = rig.alarm(alarm(4, at(4), text="alert 4"))
    assert kinds(during) == ["updated"]
    rig.alarm(alarm(5, at(30), text="alert 5"))
    ended = rig.packml(6, 60)

    stop = ended[0].stop
    assert stop.first_alarm == "alert 51176"
    assert stop.alarm_count == 3
    assert rig.alarm(alarm(6, at(70), text="after the end")) == []


def test_alarm_after_start_inside_five_seconds_can_be_first(rig: Rig):
    started = rig.packml(2, 0)
    assert started[0].stop.first_alarm is None

    updated = rig.alarm(alarm(8, at(4), text="alert 8"))
    assert updated[0].stop.first_alarm == "alert 8"

    later = rig.alarm(alarm(9, at(6), text="alert 9"))
    assert later[0].stop.first_alarm == "alert 8"
    assert later[0].stop.alarm_count == 2


def test_resets_and_info_alarms_are_not_counted(rig: Rig):
    rig.alarm(alarm(1, at(-5), state="reset"))
    rig.alarm(alarm(2, at(-4), alert_type="info"))
    started = rig.packml(2, 0)
    assert (started[0].stop.first_alarm, started[0].stop.alarm_count) == (None, 0)


def test_stop_identity_is_stacker_and_start(rig: Rig):
    rig.packml(6, 0)
    started = rig.packml(2, 10)
    assert started[0].stop.id == stop_id(7, at(10))


def test_unchanged_view_returns_nothing(rig: Rig):
    rig.packml(2, 0)
    assert rig.tick() == []
    assert rig.points(point("machine_speed", 1.0, at(5))) == []


def test_stoppers_are_tracked_per_stacker(rig: Rig):
    rig.packml(2, 0, stacker=3)
    rig.packml(2, 5, stacker=4)
    assert rig.detector.open_stop(3).started_at == at(0)
    assert rig.detector.open_stop(4).started_at == at(5)
    rig.packml(6, 20, stacker=3)
    assert rig.detector.open_stop(3) is None
    assert rig.detector.open_stop(4) is not None


def test_seeded_open_stop_is_continued_and_ended(rig: Rig, template: StackerTemplate):
    rig.packml(2, 0)
    seeded = last_stop(rig)
    fresh = StopDetector(template)
    fresh.seed_open(seeded)
    assert fresh.open_stop(7) == seeded

    rig.tracker.apply(batch(point("machine_packml_state", 6, at(40))))
    now = rig.clock.now()
    ended = fresh.update(rig.tracker.view(7, now), now, SOURCE)

    assert kinds(ended) == ["ended"]
    assert ended[0].stop.id == seeded.id
    assert ended[0].stop.ended_at == at(40)


def test_seeded_stop_ignores_a_stale_execute_from_before_it(rig: Rig, template: StackerTemplate):
    rig.packml(6, 0)
    rig.packml(2, 10)
    open_stop = last_stop(rig)
    older = open_stop.model_copy(update={"started_at": at(20), "id": stop_id(7, at(20))})
    fresh = StopDetector(template)
    fresh.seed_open(older)
    rig.tracker.apply(batch(point("machine_packml_state", 6, at(15))))
    now = rig.clock.now()
    assert fresh.update(rig.tracker.view(7, now), now, SOURCE) == []


def test_seed_open_rejects_a_closed_stop(rig: Rig, detector: StopDetector):
    rig.packml(2, 0)
    ended = rig.packml(6, 40)[0].stop
    with pytest.raises(ValueError):
        detector.seed_open(ended)


def test_repeated_stopped_points_in_one_update_start_at_the_first(rig: Rig):
    started = rig.points(
        point("machine_packml_state", 2, at(10), stacker=3),
        point("machine_packml_state", 2, at(11), stacker=3),
    )
    assert started[0].stop.started_at == at(10)

    assert rig.packml(2, 10, stacker=4)[0].stop.started_at == at(10)
    assert rig.packml(2, 11, stacker=4) == []
    assert rig.detector.open_stop(4).started_at == at(10)
    assert rig.detector.open_stop(4).id == stop_id(4, at(10))


def test_stopped_to_stopped_in_one_update_starts_at_the_first(rig: Rig):
    started = rig.points(
        point("machine_packml_state", 2, at(10)),
        point("machine_packml_state", 8, at(20)),
    )
    assert started[0].stop.started_at == at(10)
    assert started[0].stop.packml_state == 8


def test_repeated_execute_points_do_not_move_the_end(rig: Rig):
    rig.packml(2, 10, stacker=3)
    ended = rig.points(
        point("machine_packml_state", 6, at(55), stacker=3),
        point("machine_packml_state", 6, at(60), stacker=3),
    )
    assert ended[0].stop.ended_at == at(55)

    rig.packml(2, 10, stacker=4)
    assert rig.packml(6, 55, stacker=4)[0].stop.ended_at == at(55)
    assert rig.packml(6, 60, stacker=4) == []


def test_start_does_not_use_detection_time(rig: Rig):
    rig.alarm(alarm(1, at(-10), text="alert 1"))
    rig.tracker.apply(batch(point("machine_packml_state", 6, at(-20))))
    view = rig.tracker.view(7, at(-20))
    assert rig.detector.update(view, at(5000), SOURCE) == []

    started = rig.packml(2, 0)

    assert started[0].stop.first_alarm == "alert 1"


def test_a_stopped_view_with_no_start_time_is_an_error(rig: Rig, template: StackerTemplate):
    rig.tracker.apply(batch(point("machine_packml_state", 2, at(0))))
    view = rig.tracker.view(7, at(0))
    broken = dataclasses.replace(view, packml_state_since=None)
    with pytest.raises(RuntimeError, match="no data time"):
        StopDetector(template).update(broken, at(0), SOURCE)


def test_late_alarm_inside_an_ended_stop_revises_it(rig: Rig):
    rig.packml(2, 0)
    rig.packml(6, 55)

    changes = rig.alarm(alarm(7, at(50), text="late alert"))

    assert [c.kind for c in changes] == ["updated"]
    stop = changes[0].stop
    assert (stop.ended_at, stop.alarm_count) == (at(55), 1)
    assert rig.detector.open_stop(7) is None
    assert rig.alarm(alarm(8, at(52), text="later alert"))[0].stop.alarm_count == 2


def test_late_alarm_outside_the_ended_stop_changes_nothing(rig: Rig):
    rig.packml(2, 0)
    rig.packml(6, 55)
    assert rig.alarm(alarm(7, at(70))) == []


def test_late_alarm_window_is_20_min_plus_the_skew_plus_the_lookback_after_the_stop_ended(rig: Rig):
    window = 1200 + 300 + 120
    assert LATE_ALARM_WINDOW.total_seconds() == window
    rig.packml(2, 0)
    rig.packml(6, 55)
    rig.points(point("machine_speed", 1.0, at(55 + window)))
    assert [c.kind for c in rig.alarm(alarm(7, at(50)))] == ["updated"]

    rig.points(point("machine_speed", 1.0, at(55 + window + 1)))
    assert rig.alarm(alarm(8, at(51))) == []

    rig.packml(2, 3000)
    assert rig.detector.open_stop(7).alarm_count == 0


def test_an_alarm_stamped_at_the_stop_end_still_counts_when_the_stackers_clock_leads_by_300_s(
    rig: Rig,
):
    """The alarm reaches the gateway 20 min after it was stamped, and the stacker's newest point is
    stamped 300 s ahead of the gateway time (the most the skew rule trusts)."""
    rig.packml(2, 0)
    rig.packml(6, 55)
    gateway = 55 + 1200
    rig.points(point("machine_speed", 1.0, at(gateway + 300)))

    changes = rig.alarm(alarm(7, at(55), text="at the end"))

    assert [(c.kind, c.stop.alarm_count) for c in changes] == [("updated", 1)]


def test_late_window_follows_the_stackers_own_data_time(rig: Rig):
    rig.packml(2, 0)
    rig.packml(6, 55)
    rig.points(point("machine_speed", 1.0, at(5000), stacker=1))
    assert [c.kind for c in rig.alarm(alarm(7, at(50)))] == ["updated"]


def test_a_late_alarm_attaches_to_the_stop_its_timestamp_falls_in(rig: Rig):
    rig.packml(6, -10)
    rig.packml(2, 0)
    rig.packml(6, 40)
    rig.packml(2, 300)
    rig.packml(6, 340)
    rig.points(point("machine_speed", 1.0, at(900)))

    first = rig.alarm(alarm(7, at(-5), text="in the first"))
    second = rig.alarm(alarm(8, at(295), text="in the second"))

    assert [(c.kind, c.stop.started_at, c.stop.first_alarm) for c in first] == [
        ("updated", at(0), "in the first")
    ]
    assert [(c.kind, c.stop.started_at, c.stop.first_alarm) for c in second] == [
        ("updated", at(300), "in the second")
    ]
    assert [(c.stop.started_at, c.stop.alarm_count) for c in rig.changes[-2:]] == [
        (at(0), 1),
        (at(300), 1),
    ]


def test_a_late_alarm_before_the_start_becomes_the_first_alarm_of_an_open_stop(rig: Rig):
    rig.packml(6, -10)
    rig.packml(2, 100)
    rig.points(point("machine_speed", 1.0, at(700)))

    changes = rig.alarm(alarm(7, at(70), text="30 s before"))

    assert [c.kind for c in changes] == ["updated"]
    assert (changes[0].stop.first_alarm, changes[0].stop.alarm_count) == ("30 s before", 1)


def test_a_late_alarm_before_the_start_becomes_the_first_alarm_of_an_ended_stop(rig: Rig):
    rig.packml(6, -10)
    rig.packml(2, 100)
    rig.packml(6, 160)
    rig.points(point("machine_speed", 1.0, at(1000)))

    changes = rig.alarm(alarm(7, at(70), text="30 s before"))

    assert [c.kind for c in changes] == ["updated"]
    assert (changes[0].stop.first_alarm, changes[0].stop.ended_at) == ("30 s before", at(160))


def test_an_alarm_that_comes_before_the_late_stop_point_still_counts_for_the_stop(rig: Rig):
    rig.packml(6, -10)
    rig.points(point("machine_speed", 1.0, at(500)))
    rig.alarm(alarm(7, at(-100), text="before the stop"))
    rig.points(point("machine_speed", 1.0, at(501)))

    started = rig.packml(2, 0)

    assert started[0].stop.first_alarm == "before the stop"


def test_the_alarm_buffer_is_pruned_by_data_time(rig: Rig):
    rig.alarm(alarm(7, at(0), text="old"))
    rig.alarm(alarm(8, at(100), text="newer"))
    rig.points(point("machine_speed", 1.0, at(1700)))

    assert [e.text for e in rig.detector._alarms[7]] == ["newer"]


def test_re_reports_of_one_activation_count_once(rig: Rig):
    for report in range(4):
        rig.alarm(alarm(7, at(-5), event_id=f"report-{report}"))

    started = rig.packml(2, 0)
    assert started[0].stop.alarm_count == 1

    assert rig.alarm(alarm(7, at(-5), event_id="report-4")) == []
    assert rig.detector.open_stop(7).alarm_count == 1


def test_alarms_with_another_number_or_time_are_distinct_activations(rig: Rig):
    rig.alarm(alarm(7, at(-5), event_id="a"))
    rig.alarm(alarm(8, at(-5), event_id="b"))
    rig.alarm(alarm(7, at(-4), event_id="c"))
    rig.alarm(alarm(7, at(-5), event_id="d"))

    assert rig.packml(2, 0)[0].stop.alarm_count == 3


def test_one_number_and_time_with_two_texts_keeps_the_smaller_text_in_any_order(
    template: StackerTemplate,
):
    for texts in (["b", "a"], ["a", "b"]):
        clock = SourceClock("replay")
        rig = Rig(StateTracker(template, 300, clock), clock, StopDetector(template))
        revised = [rig.alarm(alarm(7, at(-5), text=text)) for text in texts]

        started = rig.packml(2, 0)
        assert (started[0].stop.first_alarm, started[0].stop.alarm_count) == ("a", 1)
        assert [bool(changes) for changes in revised] == [False, False]


def test_a_smaller_text_for_the_same_activation_revises_an_open_stop(rig: Rig):
    rig.packml(2, 0)
    rig.alarm(alarm(7, at(-5), text="b"))

    changes = rig.alarm(alarm(7, at(-5), text="a"))

    assert [(c.kind, c.stop.first_alarm, c.stop.alarm_count) for c in changes] == [
        ("updated", "a", 1)
    ]
    assert rig.alarm(alarm(7, at(-5), text="c")) == []


def test_alarms_with_the_same_time_order_by_number(rig: Rig):
    rig.alarm(alarm(20, at(-5), text="b", stacker=3))
    rig.alarm(alarm(10, at(-5), text="a", stacker=3))
    rig.alarm(alarm(10, at(-5), text="a", stacker=4))
    rig.alarm(alarm(20, at(-5), text="b", stacker=4))

    firsts = [rig.packml(2, 0, stacker=n)[0].stop.first_alarm for n in (3, 4)]

    assert firsts == ["a", "a"]
