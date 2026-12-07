from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from rca.core.clock import SourceClock
from rca.core.models import AlarmEvent, ModeEvent, StackerState, TagBatch, TagPoint
from rca.core.template import load_template
from rca.detect.state import StateTracker
from rca.ingest.store import StateInputs

T0 = datetime(2026, 5, 4, 8, 0, 0, tzinfo=UTC)
TEMPLATE = load_template(Path(__file__).parents[2] / "config" / "stacker.yaml")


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


@pytest.fixture
def clock() -> SourceClock:
    return SourceClock("replay")


@pytest.fixture
def tracker(clock: SourceClock) -> StateTracker:
    return StateTracker(TEMPLATE, freshness_s=300, clock=clock)


def state_of(tracker: StateTracker, stacker: int = 7) -> StackerState:
    return tracker.snapshot()[stacker - 1]


def test_packml_sequence(tracker: StateTracker):
    statuses = []
    for i, packml in enumerate([2, 4, 6, 11, 6]):
        changed = tracker.apply(batch(point("machine_packml_state", packml, at(i * 10))))
        assert len(changed) == 1
        statuses.append(changed[0].status)
    assert statuses == ["stopped", "suspended", "running", "stopped", "running"]


def test_manual_mode_is_suspended(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    assert state_of(tracker).status == "running"

    changed = tracker.apply(batch(point("machine_packml_mode", 3, at(5))))

    assert [s.status for s in changed] == ["suspended"]
    assert changed[0].packml_state == 6
    assert changed[0].packml_mode == 3


def test_maintenance_mode_is_suspended_and_production_mode_is_not(tracker: StateTracker):
    tracker.apply(
        batch(point("machine_packml_state", 6, at(0)), point("machine_packml_mode", 2, at(0)))
    )
    assert state_of(tracker).status == "suspended"
    tracker.apply(batch(point("machine_packml_mode", 1, at(5))))
    assert state_of(tracker).status == "running"


def test_stopped_in_manual_is_stopped(tracker: StateTracker):
    tracker.apply(
        batch(point("machine_packml_state", 2, at(0)), point("machine_packml_mode", 3, at(0)))
    )
    assert state_of(tracker).status == "stopped"


def test_stopped_in_maintenance_is_stopped(tracker: StateTracker):
    tracker.apply(
        batch(point("machine_packml_state", 11, at(0)), point("machine_packml_mode", 2, at(0)))
    )
    assert state_of(tracker).status == "stopped"


def test_held_in_production_stays_suspended(tracker: StateTracker):
    tracker.apply(
        batch(point("machine_packml_state", 4, at(0)), point("machine_packml_mode", 1, at(0)))
    )
    assert state_of(tracker).status == "suspended"


def test_suspended_state_in_manual_stays_suspended(tracker: StateTracker):
    tracker.apply(
        batch(point("machine_packml_state", 4, at(0)), point("machine_packml_mode", 3, at(0)))
    )
    assert state_of(tracker).status == "suspended"


def test_unknown_packml_state_is_unconfirmed(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    changed = tracker.apply(batch(point("machine_packml_state", 99, at(5))))
    assert [s.status for s in changed] == ["unconfirmed"]
    assert changed[0].packml_state == 99


def test_stale_becomes_unconfirmed(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    clock.observe(at(300))
    assert tracker.tick() == []
    clock.observe(at(301))

    changed = tracker.tick()

    assert [(s.stacker, s.status) for s in changed] == [(7, "unconfirmed")]
    assert changed[0].packml_state == 6
    assert tracker.tick() == []


def test_stale_stacker_recovers_with_new_event(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    clock.observe(at(400))
    tracker.tick()
    changed = tracker.apply(batch(point("machine_packml_state", 6, at(400))))
    assert [s.status for s in changed] == ["running"]
    assert changed[0].since == at(400)


def test_stale_wins_over_signals_for_other_stackers_events(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0), stacker=1)))
    tracker.apply(batch(point("machine_packml_state", 6, at(400), stacker=2)))
    tracker.tick()
    assert state_of(tracker, 1).status == "unconfirmed"
    assert state_of(tracker, 2).status == "running"


def test_counter_stall_fallback_without_packml(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("anode_cut_count", 10, at(0)), point("cathode_cut_count", 20, at(0))))
    assert state_of(tracker).status == "running"
    clock.observe(at(60))
    assert tracker.tick() == []

    clock.observe(at(61))
    changed = tracker.tick()

    assert [s.status for s in changed] == ["stopped"]
    assert changed[0].since == at(61)
    assert changed[0].packml_state is None


def test_counter_change_restarts_the_stall_timer(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("anode_cut_count", 10, at(0)), point("cathode_cut_count", 20, at(0))))
    tracker.apply(batch(point("anode_cut_count", 11, at(50))))
    clock.observe(at(100))
    assert tracker.tick() == []
    clock.observe(at(111))
    assert [s.status for s in tracker.tick()] == ["stopped"]

    changed = tracker.apply(batch(point("cathode_cut_count", 21, at(120))))

    assert [s.status for s in changed] == ["running"]
    assert changed[0].since == at(120)


def test_repeated_counter_value_does_not_count_as_change(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("anode_cut_count", 10, at(0)), point("cathode_cut_count", 20, at(0))))
    tracker.apply(
        batch(point("anode_cut_count", 10, at(40)), point("cathode_cut_count", 20, at(40)))
    )
    clock.observe(at(61))
    assert [s.status for s in tracker.tick()] == ["stopped"]


def test_counter_fallback_suspended_by_non_automatic_mode(tracker: StateTracker):
    tracker.apply(batch(point("anode_cut_count", 10, at(0))))
    changed = tracker.apply(mode("manual", at(5)))
    assert [s.status for s in changed] == ["suspended"]

    changed = tracker.apply(mode("automatic", at(10)))
    assert [s.status for s in changed] == ["running"]


def test_counter_fallback_ignores_deactivated_mode(tracker: StateTracker):
    tracker.apply(batch(point("anode_cut_count", 10, at(0))))
    tracker.apply(mode("manual", at(5), state="deactivated"))
    assert state_of(tracker).status == "running"


def test_packml_takes_priority_over_counters(tracker: StateTracker, clock: SourceClock):
    tracker.apply(
        batch(
            point("anode_cut_count", 10, at(0)),
            point("cathode_cut_count", 20, at(0)),
            point("machine_packml_state", 6, at(0)),
        )
    )
    tracker.apply(mode("manual", at(1)))
    clock.observe(at(100))
    tracker.tick()
    state = state_of(tracker)
    assert state.status == "running"


def test_no_signal_is_unconfirmed(tracker: StateTracker):
    changed = tracker.apply(batch(point("machine_speed", 1.0, at(0))))
    assert changed == []
    state = state_of(tracker)
    assert state.status == "unconfirmed"
    assert state.since is None
    assert state.last_seen == at(0)


def test_alarms_never_stop_a_running_stacker(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    for n in range(1, 51):
        tracker.apply(alarm(n, at(n)))
    state = state_of(tracker)
    assert state.status == "running"
    assert state.active_alarms == 50

    tracker.apply(alarm(1, at(60), state="reset"))
    tracker.apply(alarm(2, at(61), state="reset"))
    state = state_of(tracker)
    assert state.status == "running"
    assert state.active_alarms == 48


def test_top_alarm_is_most_recent_active_alarm_type(tracker: StateTracker):
    tracker.apply(alarm(1, at(1), text="first"))
    tracker.apply(alarm(2, at(2), text="second"))
    tracker.apply(alarm(3, at(3), alert_type="warning", text="just a warning"))
    tracker.apply(alarm(4, at(4), alert_type="info", text="just info"))
    state = state_of(tracker)
    assert state.active_alarms == 4
    assert state.top_alarm == "second"

    tracker.apply(alarm(2, at(5), state="reset", text="second"))
    assert state_of(tracker).top_alarm == "first"

    tracker.apply(alarm(1, at(6), state="reset", text="first"))
    state = state_of(tracker)
    assert state.top_alarm is None
    assert state.active_alarms == 2


def test_alarm_only_change_is_returned(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    changed = tracker.apply(alarm(1, at(1)))
    assert [(s.status, s.active_alarms, s.top_alarm) for s in changed] == [
        ("running", 1, "alarm 1")
    ]


def test_out_of_order_alarm_reset_does_not_clear_newer_activation(tracker: StateTracker):
    tracker.apply(alarm(1, at(10)))
    tracker.apply(alarm(1, at(5), state="reset"))
    assert state_of(tracker).active_alarms == 1


def test_since_is_transition_time(tracker: StateTracker):
    changed = tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    assert changed[0].since == at(0)

    # same status, new packml number, later tags: since stays at the transition
    tracker.apply(batch(point("machine_speed", 3.0, at(20))))
    assert state_of(tracker).since == at(0)

    changed = tracker.apply(batch(point("machine_packml_state", 11, at(30))))
    assert changed[0].since == at(30)

    # 4 and 11 are different PackML numbers; stopped -> stopped keeps since
    changed = tracker.apply(batch(point("machine_packml_state", 8, at(40))))
    assert changed[0].status == "stopped"
    assert changed[0].packml_state == 8
    assert changed[0].since == at(30)


def test_since_for_staleness_is_clock_now(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    clock.observe(at(350))
    changed = tracker.tick()
    assert changed[0].since == at(350)


def test_unchanged_batch_returns_nothing(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    assert tracker.apply(batch(point("machine_packml_state", 6, at(5)))) == []
    assert tracker.apply(batch(point("machine_speed", 1.0, at(6)))) == []
    assert state_of(tracker).last_seen == at(6)


def test_apply_observes_event_time_on_the_clock(tracker: StateTracker, clock: SourceClock):
    tracker.apply(mode("automatic", at(42)))
    assert clock.now() == at(42)


def test_old_packml_point_does_not_override_newer(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(10))))
    tracker.apply(batch(point("machine_packml_state", 2, at(5))))
    assert state_of(tracker).packml_state == 6


def test_snapshot_lists_all_stackers_with_unseen_unconfirmed(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0), stacker=7)))
    snap = tracker.snapshot()
    assert [s.stacker for s in snap] == list(range(1, 33))
    assert snap[6].status == "running"
    assert snap[0] == StackerState(
        stacker=1,
        status="unconfirmed",
        since=None,
        packml_state=None,
        packml_mode=None,
        active_alarms=0,
        top_alarm=None,
        last_seen=None,
    )


def test_stackers_outside_range_are_ignored(tracker: StateTracker, clock: SourceClock):
    assert tracker.apply(batch(point("machine_packml_state", 6, at(0), stacker=0))) == []
    assert tracker.apply(batch(point("machine_packml_state", 6, at(0), stacker=33))) == []
    assert tracker.apply(alarm(1, at(0), stacker=99)) == []
    assert tracker.apply(mode("manual", at(0), stacker=40)) == []
    assert all(s.status == "unconfirmed" and s.last_seen is None for s in tracker.snapshot())
    assert len(tracker.snapshot()) == 32


def test_batch_spanning_stackers_returns_each_changed(tracker: StateTracker):
    changed = tracker.apply(
        batch(
            point("machine_packml_state", 6, at(0), stacker=3),
            point("machine_packml_state", 2, at(0), stacker=5),
        )
    )
    assert sorted((s.stacker, s.status) for s in changed) == [(3, "running"), (5, "stopped")]


def test_non_numeric_packml_value_is_ignored(tracker: StateTracker):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    assert tracker.apply(batch(point("machine_packml_state", "n/a", at(5)))) == []
    assert state_of(tracker).packml_state == 6


def _inputs(**kw) -> StateInputs:
    base = {
        "packml_state": None,
        "packml_state_at": None,
        "packml_mode": None,
        "counters": {},
        "last_mode": None,
        "active_alarms": {},
        "last_seen": None,
    }
    return StateInputs(**{**base, **kw})


def test_warm_does_not_roll_back_newer_live_state(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("machine_packml_state", 6, at(100))))
    assert tracker.warm(7, _inputs(packml_state=2, packml_state_at=at(50), last_seen=at(50))) == []
    state = state_of(tracker)
    assert (state.status, state.packml_state, state.since) == ("running", 6, at(100))


def test_warm_recovers_a_state_change_the_stream_missed(tracker: StateTracker, clock: SourceClock):
    tracker.apply(batch(point("machine_packml_state", 6, at(0))))
    changed = tracker.warm(
        7, _inputs(packml_state=2, packml_state_at=at(60), last_seen=at(60), packml_mode=1)
    )
    assert [(s.stacker, s.status, s.packml_state, s.since) for s in changed] == [
        (7, "stopped", 2, at(60))
    ]
    assert tracker.warm(7, _inputs(packml_state=2, packml_state_at=at(60), last_seen=at(60))) == []


def test_warm_keeps_the_newer_of_stored_and_live_alarms(tracker: StateTracker):
    tracker.apply(alarm(9, at(100), text="newer"))
    tracker.warm(7, _inputs(active_alarms={9: alarm(9, at(50), text="older")}, last_seen=at(50)))
    assert state_of(tracker).top_alarm == "newer"
    tracker.warm(7, _inputs(active_alarms={4: alarm(4, at(120), text="late")}, last_seen=at(120)))
    assert state_of(tracker).active_alarms == 2


def test_warm_seeds_state_and_baseline(tracker: StateTracker, clock: SourceClock):
    clock.observe(at(100))
    result = tracker.warm(
        7,
        StateInputs(
            packml_state=6,
            packml_state_at=at(50),
            packml_mode=1,
            counters={},
            last_mode=None,
            active_alarms={9: alarm(9, at(80), text="belt jam")},
            last_seen=at(90),
        ),
    )
    assert [s.status for s in result] == ["running"]
    state = state_of(tracker)
    assert (state.status, state.packml_state, state.packml_mode) == ("running", 6, 1)
    assert state.since == at(50)
    assert state.active_alarms == 1
    assert state.top_alarm == "belt jam"
    assert state.last_seen == at(90)
    assert tracker.apply(batch(point("machine_packml_state", 6, at(100)))) == []


def test_warm_with_counters_only_uses_fallback(tracker: StateTracker, clock: SourceClock):
    tracker.warm(
        7,
        StateInputs(
            packml_state=None,
            packml_state_at=None,
            packml_mode=None,
            counters={"anode_cut_count": (10.0, at(0)), "cathode_cut_count": (4.0, at(10))},
            last_mode=mode("automatic", at(0)),
            active_alarms={},
            last_seen=at(10),
        ),
    )
    assert state_of(tracker).status == "running"
    clock.observe(at(71))
    assert [s.status for s in tracker.tick()] == ["stopped"]


def test_warm_of_stale_stacker_is_unconfirmed(tracker: StateTracker, clock: SourceClock):
    clock.observe(at(1000))
    tracker.warm(
        7,
        StateInputs(
            packml_state=6,
            packml_state_at=at(0),
            packml_mode=None,
            counters={},
            last_mode=None,
            active_alarms={},
            last_seen=at(0),
        ),
    )
    state = state_of(tracker)
    assert state.status == "unconfirmed"
    assert state.since == at(1000)
    assert tracker.tick() == []


def test_warm_ignores_out_of_range_stacker(tracker: StateTracker):
    tracker.warm(
        99,
        StateInputs(
            packml_state=6,
            packml_state_at=at(0),
            packml_mode=None,
            counters={},
            last_mode=None,
            active_alarms={},
            last_seen=at(0),
        ),
    )
    assert len(tracker.snapshot()) == 32


def test_a_far_future_tag_time_does_not_move_the_clock_or_last_seen(
    tracker: StateTracker, clock: SourceClock
):
    future = point("machine_packml_state", 6, at(7200)).model_copy(update={"gateway_ts": at(0)})
    tracker.apply(batch(future))
    assert clock.now() == at(0)
    assert state_of(tracker).last_seen == at(0)


def test_a_tag_time_within_the_skew_limit_is_used(tracker: StateTracker, clock: SourceClock):
    ahead = point("machine_packml_state", 6, at(300)).model_copy(update={"gateway_ts": at(0)})
    tracker.apply(batch(ahead))
    assert clock.now() == at(300)
