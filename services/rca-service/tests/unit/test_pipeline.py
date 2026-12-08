import random

import pytest
from tests.fixtures.builders import (
    STATE,
    TENSION,
    alarm,
    at,
    batch,
    mode,
    packml,
    point,
    scripted_fault,
)
from tests.fixtures.derived_rows import unstamped

from rca.core.clock import LATE_ALARM_WINDOW, SourceClock
from rca.core.models import Anomaly, BusEvent, Incident, Stop, incident_id, stop_id
from rca.core.template import AnomalyConfig, AnomalyRule, Scope, StackerTemplate
from rca.detect.pipeline import STACKER_JITTER, DerivedChanges, DetectPipeline
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.workers.detect_replay import store_changes


def make(
    template: StackerTemplate,
    clock: SourceClock,
    scope: str = "stacking:7",
    **window,
) -> DetectPipeline:
    return DetectPipeline(template, clock, 300, Scope.parse(scope), **window)


def run(pipeline: DetectPipeline, *events: BusEvent) -> DerivedChanges:
    changes = DerivedChanges()
    for event in events:
        changes = changes.merge(pipeline.feed(event))
    return changes


JITTER_S = STACKER_JITTER.total_seconds()


def clock_steps(clock: SourceClock, to: float, step: float = 5):
    """The source clock moving to `to` (seconds after T0) in steps of `step`."""
    seconds = (clock.now() - at(0)).total_seconds()
    while seconds < to:
        seconds = min(seconds + step, to)
        yield seconds


def ticks(pipeline: DetectPipeline, clock: SourceClock, to: float, step: float = 5):
    """What a replay does: observe the next tick time, then tick the pipeline."""
    for seconds in clock_steps(clock, to, step):
        clock.observe(at(seconds))
        yield pipeline.tick()


def other_stacker(pipeline: DetectPipeline, to: float, step: float = 5):
    """What the live feed does: points of stacker 8 (out of scope) move the shared clock, and the
    worker's own tick runs after them."""
    for seconds in clock_steps(pipeline.clock, to, step):
        moved = pipeline.feed(batch(point(TENSION, 1.0, at(seconds), 8)))
        yield moved.merge(pipeline.tick())


def merged(steps) -> DerivedChanges:
    changes = DerivedChanges()
    for step in steps:
        changes = changes.merge(step)
    return changes


def advance(pipeline: DetectPipeline, clock: SourceClock, to: float) -> DerivedChanges:
    return merged(ticks(pipeline, clock, to))


def advance_by_other_stacker(pipeline: DetectPipeline, to: float) -> DerivedChanges:
    return merged(other_stacker(pipeline, to))


@pytest.fixture
def zscore_template(template: StackerTemplate) -> StackerTemplate:
    rule = AnomalyRule(tag_pattern=".*", ewma=None)
    config = AnomalyConfig(exclude_patterns=template.anomaly.exclude_patterns, rules=[rule])
    return template.model_copy(update={"anomaly": config})


def open_anomaly(pipeline: DetectPipeline, *, counter_fallback: bool = False) -> Anomaly:
    """Running, 70 calm tension samples (-99..-30), then 3 x3 samples (-29..-27): one open
    anomaly. With `counter_fallback` the stacker has no PackML and runs on its cut counter."""
    rng = random.Random(2)
    out = DerivedChanges() if counter_fallback else pipeline.feed(packml(6, -100))
    for i in range(73):
        points = [point(TENSION, rng.gauss(10.0, 0.1) * (3 if i >= 70 else 1), at(-99 + i))]
        if counter_fallback:
            points.append(point("anode_cut_count", i, at(-99 + i)))
        out = out.merge(pipeline.feed(batch(*points)))
    (opened,) = out.anomalies
    assert opened.ended_at is None
    return opened


def stored_stop(start: float, end: float | None = None) -> Stop:
    return Stop(
        id=stop_id(7, at(start)),
        stacker=7,
        started_at=at(start),
        ended_at=None if end is None else at(end),
        duration_s=None if end is None else end - start,
        packml_state=2,
        packml_mode=1,
        source="replay",
    )


def stored_incident(stops: list[Stop], **extra) -> Incident:
    fields = {"status": "open", **extra}
    return Incident(
        id=incident_id(7, stops[0].started_at),
        stacker=7,
        title="Stop on stacker 07",
        started_at=stops[0].started_at,
        ended_at=stops[-1].ended_at,
        downtime_s=sum(s.duration_s or 0 for s in stops),
        stop_count=len(stops),
        manual=False,
        source="replay",
        **fields,
    )


def test_batch_with_stop_and_restart_records_one_stop(template, clock):
    pipeline = make(template, clock)
    out = pipeline.feed(
        batch(
            point(STATE, 6, at(50)),
            point(STATE, 6, at(0)),
            point(STATE, 2, at(10)),
        )
    )

    (stop,) = out.stops
    assert (stop.started_at, stop.ended_at, stop.duration_s) == (at(10), at(50), 40)
    (incident,) = out.incidents
    assert incident.id == incident_id(7, at(10))
    assert stop.incident_id == incident.id
    assert incident.ended_at == at(50)


def test_stop_and_restart_inside_one_message_with_other_tags(template, clock):
    pipeline = make(template, clock)
    out = pipeline.feed(
        batch(
            point(STATE, 2, at(10)),
            point(TENSION, 5.0, at(20)),
            point(STATE, 6, at(60)),
            point(STATE, 6, at(0)),
        )
    )
    (stop,) = out.stops
    assert (stop.started_at, stop.ended_at) == (at(10), at(60))


def test_points_of_one_instant_are_fed_mode_then_state_then_process_values(template, clock):
    mode_point = point("machine_packml_mode", 3, at(10))
    state_point = point(STATE, 2, at(10))
    sample = point(TENSION, 5.0, at(10))
    for payload in ([state_point, mode_point, sample], [sample, mode_point, state_point]):
        out = run(make(template, SourceClock("replay")), packml(6, 0), batch(*payload))
        (stop,) = out.stops
        assert (stop.packml_mode, stop.manual) == (3, True)


def test_a_sample_at_the_execute_instant_counts_as_running_in_any_payload_order(
    zscore_template,
):
    def anomalies(*same_instant_order: int):
        pipeline = make(zscore_template, SourceClock("replay"))
        events = [packml(6, -100)]
        events += [batch(point(TENSION, 10.0 + (i % 3) * 0.05, at(-99 + i))) for i in range(70)]
        events.append(packml(2, -20))
        same = [point(STATE, 6, at(0)), point(TENSION, 30.0, at(0))]
        events.append(batch(*(same[i] for i in same_instant_order)))
        events += [batch(point(TENSION, 30.0, at(0.5 * k))) for k in range(1, 4)]
        return sorted((a.started_at, a.id) for a in run(pipeline, *events).anomalies)

    state_first = anomalies(0, 1)
    assert state_first and state_first[0][0] == at(0)
    assert anomalies(1, 0) == state_first


def test_duplicate_events_do_not_double_count(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    events = [*scripted_fault(), mode("manual", at(-50))]
    first = run(pipeline, *events)
    assert pipeline.duplicates == 0

    second = run(pipeline, *events)

    assert second.empty
    assert pipeline.duplicates > 0
    (stop,) = first.stops
    assert stop.alarm_count == 1
    assert len(first.incidents) == 1
    assert len(first.anomalies) == 1
    assert pipeline.skipped == 0


def test_duplicate_alarm_alone_is_dropped_and_counted(template, clock):
    pipeline = make(template, clock)
    pipeline.feed(alarm(51176, at(-5)))
    assert pipeline.duplicates == 0
    assert pipeline.feed(alarm(51176, at(-5))).empty
    assert pipeline.duplicates == 1


def test_alarm_seen_long_ago_is_not_a_duplicate(template, clock):
    pipeline = make(template, clock)
    pipeline.feed(alarm(51176, at(0)))
    pipeline.feed(alarm(51177, at(16 * 60)))
    pipeline.feed(alarm(51176, at(0)))
    assert pipeline.duplicates == 0


def test_alarm_redelivered_during_a_long_open_stop_is_not_double_counted(template, clock):
    pipeline = make(template, clock)
    alarm_event = alarm(51176, at(-5))
    run(pipeline, packml(6, -10), alarm_event, packml(2, 0))
    for seconds in range(60, 601, 60):
        pipeline.feed(batch(point(TENSION, 1.0, at(seconds))))

    out = pipeline.feed(alarm_event)

    assert out.empty
    assert pipeline.duplicates == 1
    ended = pipeline.feed(packml(6, 610))
    (stop,) = ended.stops
    assert stop.alarm_count == 1


def test_dedupe_memory_ages_with_the_source_clock_not_with_event_times(template, clock):
    pipeline = make(template, clock)
    alarm_event = alarm(51176, at(0))
    pipeline.feed(alarm_event)
    for seconds in range(60, 20 * 60 + 1, 60):
        pipeline.feed(batch(point(TENSION, 1.0, at(seconds))))

    pipeline.feed(alarm_event)

    assert pipeline.duplicates == 0


def test_scripted_fault_gives_one_incident_with_alarm_and_anomaly(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    events = scripted_fault()
    out = run(pipeline, *events[:-1])
    out = out.merge(pipeline.tick())
    out = out.merge(pipeline.feed(events[-1]))

    (incident,) = out.incidents
    assert incident.title == "alarm 51176"
    assert incident.status == "open"
    (stop,) = out.stops
    assert stop.first_alarm == "alarm 51176"
    assert stop.alarm_count == 1
    assert stop.incident_id == incident.id
    (anomaly,) = out.anomalies
    assert anomaly.tag == TENSION
    assert anomaly.direction == "high"
    assert anomaly.ended_at is not None and anomaly.ended_at < at(0)


def test_stop_closes_an_open_anomaly_at_its_start(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    opened = open_anomaly(pipeline)

    closed = pipeline.feed(packml(2, 0))
    (anomaly,) = closed.anomalies
    assert anomaly.id == opened.id
    assert anomaly.ended_at == at(0)


def test_packml_mode_change_to_suspended_closes_an_open_anomaly_there(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    opened = open_anomaly(pipeline)

    closed = pipeline.feed(batch(point("machine_packml_mode", 3, at(-20))))

    (anomaly,) = closed.anomalies
    assert anomaly.id == opened.id
    assert anomaly.ended_at == at(-20)
    assert closed.stops == ()


def test_mode_event_on_a_counter_fallback_stacker_closes_an_open_anomaly(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    opened = open_anomaly(pipeline, counter_fallback=True)

    closed = pipeline.feed(mode("manual", at(-20)))

    (anomaly,) = closed.anomalies
    assert anomaly.id == opened.id
    assert anomaly.ended_at == at(-20)


def test_silence_past_freshness_closes_an_open_anomaly_at_last_seen(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    opened = open_anomaly(pipeline)
    assert pipeline.tick().anomalies == ()

    closed = advance(pipeline, clock, 320)

    (anomaly,) = closed.anomalies
    assert anomaly.id == opened.id
    assert anomaly.ended_at == at(-27)
    assert closed.stops == ()
    assert pipeline.tick().anomalies == ()


def test_anomaly_closed_by_leaving_running_stays_closed_when_it_runs_again(zscore_template, clock):
    pipeline = make(zscore_template, clock)
    open_anomaly(pipeline)
    pipeline.feed(batch(point("machine_packml_mode", 3, at(-20))))
    back = pipeline.feed(batch(point("machine_packml_mode", 1, at(-10))))
    assert back.anomalies == ()


def test_emit_from_discards_pre_roll_outputs(template, clock):
    pipeline = make(template, clock, emit_from={7: at(100)})
    early = run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40))
    assert early.empty

    later = run(pipeline, packml(2, 200), packml(6, 240))
    (stop,) = later.stops
    assert stop.started_at == at(200)
    assert [i.started_at for i in later.incidents] == [at(200)]


def test_emit_from_applies_per_stacker(template, clock):
    pipeline = make(template, clock, "stacking:7,8", emit_from={7: at(100)})
    out = run(pipeline, packml(6, -10, 8), packml(2, 0, 8), packml(6, 40, 8))
    assert [s.stacker for s in out.stops] == [8]


def test_emit_until_discards_later_outputs(template, clock):
    pipeline = make(template, clock, emit_until=at(200))
    out = run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40), packml(2, 300), packml(6, 350))
    assert [s.started_at for s in out.stops] == [at(0)]
    assert [i.started_at for i in out.incidents] == [at(0)]


def test_seeded_incident_before_emit_from_is_still_updated(template, clock):
    first = stored_stop(-100, -50)
    stored = stored_incident([first])
    pipeline = make(template, clock, emit_from={7: at(0)})
    pipeline.seed(stored, [first])

    out = run(pipeline, packml(6, -20), packml(2, 10), packml(6, 50))

    (incident,) = out.incidents
    assert incident.id == stored.id
    assert incident.stop_count == 2
    assert [s.incident_id for s in out.stops] == [stored.id]


def test_seeded_running_incident_is_silent_until_emit_from(template, clock):
    done, running = stored_stop(-300, -250), stored_stop(-200)
    stored = stored_incident([done, running])
    pipeline = make(template, clock, emit_from={7: at(0)})
    pipeline.seed(stored, [done, running])

    pre_roll = run(
        pipeline,
        packml(6, -310),
        packml(2, -300),
        packml(6, -250),
        packml(2, -200),
        batch(point(TENSION, 5.0, at(-100))),
        batch(point(TENSION, 5.0, at(-50))),
    )
    assert pre_roll.empty

    out = pipeline.feed(packml(6, 20))

    (incident,) = out.incidents
    assert incident.id == stored.id
    assert (incident.stop_count, incident.ended_at, incident.downtime_s) == (2, at(20), 270)
    (stop,) = out.stops
    assert (stop.id, stop.started_at, stop.ended_at) == (running.id, at(-200), at(20))
    assert stop.incident_id == stored.id


def test_seeded_running_incident_that_started_before_emit_until_is_emitted_with_its_final_state(
    template, clock
):
    running = stored_stop(-200)
    pipeline = make(template, clock, emit_until=at(10))
    pipeline.seed(stored_incident([running]), [running])

    out = run(pipeline, packml(6, -310), packml(2, -200), packml(6, 20))

    (stop,) = out.stops
    assert (stop.started_at, stop.ended_at) == (at(-200), at(20))
    (incident,) = out.incidents
    assert incident.id == incident_id(7, at(-200)) and incident.ended_at == at(20)


def test_stop_that_starts_at_emit_until_is_not_emitted_even_when_seeded(template, clock):
    running = stored_stop(10)
    pipeline = make(template, clock, emit_until=at(10))
    pipeline.seed(stored_incident([running]), [running])

    out = run(pipeline, packml(6, 0), packml(2, 10), packml(6, 60))

    assert out.empty


def test_duplicate_point_still_ticks_the_builder_with_the_moved_clock(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0), batch(point(TENSION, 1.0, at(10))))
    clock.observe(at(40))
    assert pipeline.feed(batch(point(TENSION, 1.0, at(10)))).incidents == ()
    clock.observe(at(70))

    out = pipeline.feed(batch(point(TENSION, 1.0, at(10))))

    (incident,) = out.incidents
    assert incident.started_at == at(0)
    assert pipeline.duplicates == 2


def test_duplicate_alarm_still_ticks_the_builder_with_the_moved_clock(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0), alarm(51176, at(10)))
    clock.observe(at(40))
    assert pipeline.feed(alarm(51176, at(10))).incidents == ()
    clock.observe(at(70))

    out = pipeline.feed(alarm(51176, at(10)))

    (incident,) = out.incidents
    assert incident.started_at == at(0)
    assert pipeline.duplicates == 2


def test_out_of_scope_stacker_is_ignored_but_moves_the_clock(template, clock):
    pipeline = make(template, clock)
    out = run(
        pipeline,
        packml(2, 0, 8),
        batch(point(TENSION, 5.0, at(1), 8)),
        alarm(51176, at(2), stacker=8),
        mode("manual", at(3), stacker=8),
    )
    assert out.empty
    assert pipeline.duplicates == 0
    assert clock.now() == at(3)
    assert pipeline.feed(alarm(51176, at(2), stacker=8)).empty
    assert pipeline.duplicates == 0


def test_out_of_scope_point_with_a_skewed_timestamp_does_not_move_the_clock_past_the_gateway(
    template, clock
):
    pipeline = make(template, clock)
    skewed = point(TENSION, 5.0, at(100_000), 8).model_copy(update={"gateway_ts": at(5)})
    pipeline.feed(batch(skewed))
    assert clock.now() == at(5)


def test_stacker_outside_the_template_does_not_move_the_clock(template, clock):
    pipeline = make(template, clock)
    pipeline.feed(packml(2, 0, 99))
    assert not clock.observed


def test_a_quiet_stacker_gets_its_incident_after_30_s_plus_the_jitter_allowance(template, clock):
    pipeline = make(template, clock)
    started = run(pipeline, packml(2, 0))
    assert [s.ended_at for s in started.stops] == [None]
    assert started.incidents == ()

    assert advance_by_other_stacker(pipeline, JITTER_S + 29).incidents == ()
    out = advance_by_other_stacker(pipeline, JITTER_S + 31)

    (incident,) = out.incidents
    assert incident.id == incident_id(7, at(0))
    assert incident.status == "open"
    assert incident.ended_at is None
    assert [s.incident_id for s in out.stops] == [incident.id]
    assert out.anomalies == ()


def test_a_quiet_stacker_is_resolved_after_120_s_plus_the_jitter_allowance(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0))
    advance(pipeline, clock, 39)
    run(pipeline, packml(6, 40))

    assert advance_by_other_stacker(pipeline, 40 + 120 + JITTER_S - 2).incidents == ()
    out = advance_by_other_stacker(pipeline, 40 + 120 + JITTER_S + 2)

    (incident,) = out.incidents
    assert incident.status == "resolved"


def test_a_stacker_that_stays_silent_is_flagged_as_a_data_gap_only_after_freshness_plus_jitter(
    template, clock
):
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0))

    quiet = advance_by_other_stacker(pipeline, 300 + JITTER_S - 2)
    assert not any(s.data_gap for s in quiet.stops)
    gap = advance_by_other_stacker(pipeline, 300 + JITTER_S + 3)

    assert [s.data_gap for s in gap.stops] == [True]


def test_a_stacker_that_leads_the_gateway_does_not_open_a_data_gap_on_one_path_only(
    template, clock
):
    """Stacker 8 stamps 49 s ahead: the shared clock is 49 s ahead of stacker 7's data, which used
    to flag a gap on the live path at 252 s of silence while the recompute (stacker 7 only) did
    not."""
    live = make(template, clock)
    run(live, packml(2, 0), packml(6, 49, stacker=8))
    out = advance_by_other_stacker(live, 49 + 280)

    recompute_clock = SourceClock("replay")
    recompute = make(template, recompute_clock)
    run(recompute, packml(2, 0))
    reference = advance(recompute, recompute_clock, 280)

    assert not any(s.data_gap for s in out.stops)
    assert not any(s.data_gap for s in reference.stops)


def test_a_stacker_that_stays_silent_has_the_same_downtime_on_a_ticking_and_an_event_clock(
    template, clock
):
    live = make(template, clock)
    run(live, packml(2, 0))
    seen = advance_by_other_stacker(live, 150).incidents

    other_clock = SourceClock("replay")
    other = make(template, other_clock)
    run(other, packml(2, 0))
    reference = advance(other, other_clock, 150).incidents

    assert [i.downtime_s for i in seen] == [i.downtime_s for i in reference]
    assert seen and seen[-1].downtime_s == 150 - JITTER_S


def test_a_stackers_clock_never_goes_backwards(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0))
    downtimes: list[float] = []

    def collect(changes: DerivedChanges) -> None:
        downtimes.extend(i.downtime_s for i in changes.incidents)

    for changes in other_stacker(pipeline, 100):
        collect(changes)
    collect(pipeline.feed(batch(point(TENSION, 1.0, at(65)))))  # behind the idle-extended clock
    for changes in other_stacker(pipeline, 200):
        collect(changes)
    collect(pipeline.feed(batch(point(TENSION, 1.0, at(66)))))

    assert downtimes == sorted(downtimes)
    assert len(set(downtimes)) >= 4


def test_the_clock_of_a_stacker_that_leads_the_gateway_by_far_is_not_used_for_this_one(
    template, clock
):
    """Stacker 8 appears for the first time 300 s ahead (the most the skew rule trusts)."""
    out = run(
        make(template, clock),
        packml(6, 0),
        packml(2, 1),
        packml(6, 300, stacker=8),
        packml(6, 9),
    )

    (stop,) = out.stops
    assert stop.short and stop.incident_id is None
    assert out.incidents == ()


def test_another_stacker_advancing_during_a_short_stop_does_not_promote_it(template, clock):
    pipeline = make(template, clock)
    out = run(
        pipeline,
        packml(6, 0),
        packml(2, 1),
        packml(6, 50, stacker=8),
        packml(6, 54, stacker=8),
        packml(6, 58, stacker=8),
        packml(6, 9),
    )

    (stop,) = out.stops
    assert stop.short and stop.incident_id is None
    assert out.incidents == ()


def test_a_stacker_that_keeps_sending_is_not_resolved_by_another_stackers_clock(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40))

    out = run(pipeline, packml(6, 49, 8), batch(point(TENSION, 1.0, at(41))))
    out = out.merge(pipeline.feed(batch(point(TENSION, 1.0, at(161), 8))))

    assert [i.status for i in out.incidents] == []
    assert [i.status for i in pipeline.feed(batch(point(TENSION, 1.0, at(161)))).incidents] == [
        "resolved"
    ]


def test_a_short_stop_is_not_promoted_when_another_stackers_clock_runs_ahead(template, clock):
    """Stacker 8's PLC clock is 49 s ahead of the gateway (trusted: under the 300-s rule)."""
    live = make(template, clock)
    out = run(live, packml(6, 0), packml(6, 49, stacker=8), packml(7, 1), packml(6, 9))
    reference = run(make(template, SourceClock("replay")), packml(6, 0), packml(7, 1), packml(6, 9))

    (stop,) = out.stops
    assert stop.short and stop.incident_id is None
    assert out.incidents == () and reference.incidents == ()
    assert out.stops == reference.stops


def test_tick_alone_creates_the_incident_when_the_clock_moves(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0))
    assert pipeline.tick().incidents == ()

    out = advance(pipeline, clock, 301)

    (incident,) = out.incidents
    assert incident.started_at == at(0)
    assert pipeline.tick().incidents == ()


def test_a_clock_step_over_30_s_counts_as_30_s(template, clock):
    """A replay gap, or a stacker that first shows up far ahead, must not age the others."""
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0))

    clock.observe(at(1000))

    assert pipeline.tick().incidents == ()
    assert advance(pipeline, clock, 1000 + 29).incidents == ()
    assert [i.started_at for i in advance(pipeline, clock, 1000 + 31).incidents] == [at(0)]


def test_use_clock_switches_tracker_and_builder(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(2, 0))
    live_clock = SourceClock("replay")
    live_clock.observe(at(310))

    pipeline.use_clock(live_clock)
    assert pipeline.tick().incidents == ()
    out = advance(pipeline, live_clock, 310 + 60)

    (incident,) = out.incidents
    assert incident.started_at == at(0)


def test_far_future_timestamp_cannot_block_a_tag_or_advance_the_clock(template, clock):
    pipeline = make(template, clock)
    skewed = point(STATE, 6, at(100_000)).model_copy(update={"gateway_ts": at(5)})
    pipeline.feed(batch(skewed))
    assert clock.now() == at(5)

    out = run(pipeline, packml(2, 10), packml(6, 50))

    assert pipeline.duplicates == 0
    (stop,) = out.stops
    assert (stop.started_at, stop.ended_at) == (at(10), at(50))


def test_late_alarm_revision_reaches_the_incident(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40))
    out = pipeline.feed(alarm(51176, at(-3)))

    (stop,) = out.stops
    assert stop.alarm_count == 1
    assert stop.ended_at == at(40)
    (incident,) = out.incidents
    assert incident.title == "alarm 51176"


def test_a_late_alarm_revises_the_stop_and_the_resolved_incident_15_min_after_the_stop(
    template, clock
):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40))
    resolved = pipeline.feed(batch(point(TENSION, 1.0, at(940))))
    assert [i.status for i in resolved.incidents] == ["resolved"]

    out = pipeline.feed(alarm(51176, at(-3)))

    (stop,) = out.stops
    assert (stop.alarm_count, stop.first_alarm, stop.ended_at) == (1, "alarm 51176", at(40))
    (incident,) = out.incidents
    assert (incident.status, incident.title) == ("resolved", "alarm 51176")
    assert stop.incident_id == incident.id


async def test_a_late_alarm_after_a_quiet_stretch_revises_stop_and_incident_like_a_recompute(
    template, clock
):
    """A quiet stacker's own clock runs ahead of its data time (2000 s here), but the stop
    detector holds the ended stop for 1620 s of *data* time, so the late alarm still revises it:
    the incident must follow, and the stop keep its link."""
    live = InMemoryDerivedStore()
    pipeline = make(template, clock)
    for changes in (
        run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40)),
        advance_by_other_stacker(pipeline, 2000),
        pipeline.feed(alarm(51176, at(-3))),
    ):
        await store_changes(live, changes)

    replayed_clock = SourceClock("replay")
    replayed = InMemoryDerivedStore()
    again = make(template, replayed_clock)
    for changes in (
        run(again, packml(6, -10), alarm(51176, at(-3)), packml(2, 0), packml(6, 40)),
        advance_by_other_stacker(again, 2000),
    ):
        await store_changes(replayed, changes)

    (stop,) = await live.stops(7, at(-1_000), at(1_000), True, 10)
    assert stop.incident_id == incident_id(7, at(0))
    assert (stop.alarm_count, stop.first_alarm) == (1, "alarm 51176")
    assert await live.stops(7, at(-1_000), at(1_000), True, 10) == await replayed.stops(
        7, at(-1_000), at(1_000), True, 10
    )
    (incident,) = await live.incidents(7, None, at(-1_000), at(1_000), 10)
    assert incident.title == "alarm 51176"
    assert unstamped([incident]) == unstamped(
        await replayed.incidents(7, None, at(-1_000), at(1_000), 10)
    )


def test_the_builder_forgets_an_incident_when_the_detector_releases_its_last_stop(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40))
    advance_by_other_stacker(pipeline, 2000)
    assert pipeline._builder._by_incident  # a quiet stacker's incident is held, not timed out

    pipeline.feed(batch(point(TENSION, 1.0, at(40 + LATE_ALARM_WINDOW.total_seconds()))))
    assert pipeline._builder._by_incident
    pipeline.feed(batch(point(TENSION, 1.0, at(41 + LATE_ALARM_WINDOW.total_seconds()))))

    assert pipeline._builder._by_incident == {} and pipeline._builder._by_stop == {}


def test_a_group_released_in_the_same_feed_is_resolved_before_it_is_forgotten(template, clock):
    """The stop ended, the ticks stopped (the bus was down), the stacker stayed silent for more than
    the late-alarm window: the next point releases the stop and the same feed must resolve the
    incident, as the 5-s ticks of a recompute did."""
    pipeline = make(template, clock)
    (open_incident,) = run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40)).incidents
    assert open_incident.status == "open"

    later = pipeline.feed(batch(point(TENSION, 1.0, at(1700))))

    (resolved,) = later.incidents
    assert (resolved.status, resolved.ended_at) == ("resolved", at(40))
    assert pipeline._builder._by_incident == {}

    recompute_clock = SourceClock("replay")
    again = make(template, recompute_clock)
    reference = run(again, packml(6, -10), packml(2, 0), packml(6, 40))
    reference = reference.merge(advance(again, recompute_clock, 1699))
    reference = reference.merge(again.feed(batch(point(TENSION, 1.0, at(1700)))))
    assert reference.incidents == (resolved,)


def test_a_late_alarm_stamped_before_the_start_becomes_the_first_alarm(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0))
    pipeline.feed(batch(point(TENSION, 1.0, at(600))))

    out = pipeline.feed(alarm(51176, at(-30)))

    (stop,) = out.stops
    assert (stop.first_alarm, stop.alarm_count, stop.ended_at) == ("alarm 51176", 1, None)


def test_re_reports_with_a_new_event_id_are_duplicates(template, clock):
    pipeline = make(template, clock)
    run(pipeline, packml(6, -10), packml(2, 0))
    reports = [alarm(51176, at(-3), event_id=f"report-{n}") for n in range(4)]

    out = run(pipeline, *reports)

    assert pipeline.duplicates == 3
    (stop,) = out.stops
    assert stop.alarm_count == 1


def test_the_same_alarm_number_and_time_on_two_stackers_are_two_alarms(template, clock):
    pipeline = make(template, clock, scope="stacking:7,8")
    run(pipeline, packml(6, -10), packml(6, -10, 8))
    reports = [alarm(51176, at(-3), stacker=7), alarm(51176, at(-3), stacker=8)]

    out = run(pipeline, *reports, packml(2, 0), packml(2, 0, 8))

    assert pipeline.duplicates == 0
    assert sorted((s.stacker, s.alarm_count) for s in out.stops) == [(7, 1), (8, 1)]


def test_two_texts_for_one_alarm_number_and_time_give_one_alarm_with_the_smaller_text(
    template, clock
):
    texts = ["b first seen", "a second seen"]
    for order in (texts, texts[::-1]):
        pipeline = make(template, SourceClock("replay"))
        run(pipeline, packml(6, -10))
        out = run(pipeline, *(alarm(51176, at(-3), text=text) for text in order), packml(2, 0))

        (stop,) = out.stops
        assert (stop.first_alarm, stop.alarm_count) == ("a second seen", 1)


def test_short_stop_is_returned_without_an_incident(template, clock):
    pipeline = make(template, clock)
    out = run(pipeline, packml(6, -10), packml(2, 0), packml(6, 10))
    (stop,) = out.stops
    assert stop.short is True
    assert stop.incident_id is None
    assert out.incidents == ()


def test_stop_changes_for_one_stop_collapse_to_the_latest(template, clock):
    pipeline = make(template, clock)
    out = pipeline.feed(batch(point(STATE, 2, at(0)), point(STATE, 6, at(45))))
    assert len(out.stops) == 1
    assert out.stops[0].ended_at == at(45)


def test_a_marked_dismissed_incident_absorbs_no_later_stop(template, clock):
    pipeline = make(template, clock)
    out = run(pipeline, packml(6, -10), packml(2, 0), packml(6, 40))
    (incident,) = out.incidents

    pipeline.mark_dismissed(incident.id)

    later = run(pipeline, packml(2, 100), packml(6, 140))
    (next_incident,) = later.incidents
    assert next_incident.id == incident_id(7, at(100)) and next_incident.stop_count == 1


def test_seeded_dismissed_incident_absorbs_only_its_own_stops(template, clock):
    old = stored_stop(-100, -50)
    dismissed = stored_incident(
        [old],
        status="dismissed",
        dismissed_by="Ada",
        dismissed_by_sub="user-1",
        dismissed_at=at(-40),
        dismiss_reason="noise",
    )
    pipeline = make(template, clock)
    pipeline.seed(dismissed, [old])

    out = run(pipeline, packml(6, -20), packml(2, 10), packml(6, 50))

    (incident,) = out.incidents
    assert incident.id == incident_id(7, at(10))
    assert incident.stop_count == 1
    assert incident.status == "open"


def test_results_do_not_depend_on_the_wall_clock(zscore_template):
    def ids(events: list[BusEvent]) -> list:
        pipeline = make(zscore_template, SourceClock("replay"))
        out = run(pipeline, *events)
        return [
            [s.id for s in out.stops],
            [i.id for i in out.incidents],
            [a.id for a in out.anomalies],
        ]

    events = scripted_fault()
    assert ids(events) == ids(events)
    assert ids(events)[1] != []


def test_derived_changes_merge_keeps_the_latest_copy_in_first_position(template, clock):
    pipeline = make(template, clock)
    started = pipeline.feed(packml(2, 0))
    ended = pipeline.feed(packml(6, 45))
    merged = started.merge(ended)
    assert [s.ended_at for s in merged.stops] == [at(45)]
    assert DerivedChanges().empty
    assert not merged.empty


def test_the_emit_window_can_be_replaced_and_reopened(template, clock):
    closed = make(template, clock, emit_from={7: at(1000)})
    assert closed.stackers == [7] and closed.clock is clock
    assert run(closed, *scripted_fault()).incidents == ()  # the fault is before the window

    reopened = make(template, SourceClock("replay"), emit_from={7: at(1000)})
    reopened.set_emit_window()
    assert len(run(reopened, *scripted_fault()).incidents) == 1

    narrowed = make(template, SourceClock("replay"))
    narrowed.set_emit_window({7: at(-1000)}, emit_until=at(10))
    assert [i.started_at for i in run(narrowed, *scripted_fault()).incidents] == [at(0)]
