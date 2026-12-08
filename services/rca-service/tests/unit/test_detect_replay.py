import pytest
from structlog.testing import capture_logs
from tests.fixtures.builders import (
    STATE,
    TENSION,
    alarm,
    at,
    batch,
    packml,
    point,
    scripted_fault,
)
from tests.fixtures.derived_rows import (
    LATER,
    all_incidents,
    fail_once,
    new_pipeline,
    row_counts,
    run_catch_up,
    snapshot,
    stop_events,
    unstamped,
)

from rca.core.lock import InMemoryWriterLock
from rca.core.template import AnomalyConfig, AnomalyRule
from rca.detect.pipeline import DerivedChanges, DetectPipeline
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.ingest.memory import InMemoryStore
from rca.workers import detect_replay
from rca.workers.detect_replay import RecomputeReport, catch_up, recompute, store_changes

# A stop 0..45 with an alarm and an anomaly, a second stop 1000..1060, data until 3000.
EVENTS = [*scripted_fault(), packml(2, 1000), packml(6, 1060), batch(point("x", 1.0, at(3000)))]


async def recompute_range(settings, template, store, start: float, end: float):
    derived = InMemoryDerivedStore()
    await recompute(settings, template, store, derived, InMemoryWriterLock(), 7, at(start), at(end))
    return derived


@pytest.mark.parametrize(
    "end",
    [30, 50, 1030, 1065],
    ids=["cuts-a-stop", "just-after-incident-end", "cuts-2nd", "2nd-end"],
)
async def test_a_sub_range_comes_out_like_the_same_part_of_a_full_recompute(
    template, store, replay_settings, end
):
    await store.write(EVENTS)
    full = await recompute_range(replay_settings, template, store, -200, 4000)
    part = await recompute_range(replay_settings, template, store, -200, end)

    expected = await snapshot(full, before=at(end))
    assert expected["stops"] and expected["incidents"]
    assert await snapshot(part) == expected
    assert {i["status"] for i in expected["incidents"]} == {"resolved"}


async def test_catch_up_is_idempotent(template, store, derived):
    await store.write(scripted_fault())

    first_events = await run_catch_up(template, store, derived)
    first = await row_counts(derived)
    [incident] = await all_incidents(derived)
    second_events = await run_catch_up(template, store, derived)

    assert first_events == second_events > 0
    assert first[:2] == (1, 1) and first[2] >= 1
    assert await row_counts(derived) == first
    assert unstamped(await all_incidents(derived)) == unstamped([incident])


async def test_catch_up_without_data_does_nothing(template, store, derived):
    assert await run_catch_up(template, store, derived) == 0
    assert await row_counts(derived) == (0, 0, 0)


async def test_catch_up_ticks_every_5_seconds_of_event_time(template, store, derived):
    await store.write([packml(6, -100), packml(2, 0), batch(point("x", 1.0, at(340)))])
    written: list[DerivedChanges] = []

    async def write(changes: DerivedChanges) -> None:
        written.append(changes)

    await run_catch_up(template, store, derived, write)

    created = [i for c in written for i in c.incidents]
    # the stacker is silent from 0 to 340: its own clock keeps going once the 30-s jitter allowance
    # is used up, so the ticks create the incident at 60 s and re-emit it every 30 s, and the
    # event at 340 s only adds the last row
    assert [i.downtime_s for i in created] == [*range(30, 301, 30), 340]
    assert all(i.ended_at is None for i in created)


async def test_catch_up_reproduces_the_anomalies_a_full_run_found_after_a_long_flagged_level(
    template, store, derived, replay_settings
):
    """A level shift that is flagged for 30 min leaves the EWMA baseline frozen at the old level. A
    catch-up that starts inside that period seeds on the shifted level and misses the next
    anomaly; its pre-roll has to reach back to the calm before the shift."""
    stop = 8000
    events = [packml(6, -1)]
    for second in range(stop):
        shifted = stop - 2450 <= second < stop - 650
        spike = stop - 300 <= second < stop - 295
        value = 30.0 if shifted else 11.0 if spike else 10.0
        sample = [point(TENSION, value, at(second))]
        if second % 60 == 0:  # the PLC repeats its state, so a replay window always knows it
            sample.append(point(STATE, 6, at(second)))
        events.append(batch(*sample))
    events += [packml(2, stop), packml(6, stop + 60)]
    ewma_only = template.model_copy(
        update={
            "anomaly": AnomalyConfig(
                exclude_patterns=template.anomaly.exclude_patterns,
                rules=[AnomalyRule(tag_pattern=".*", zscore=None)],
            )
        }
    )
    await store.write(events)
    full = InMemoryDerivedStore()
    await recompute(
        replay_settings, ewma_only, store, full, InMemoryWriterLock(), 7, at(-200), at(9000)
    )
    emit_from = at(stop - 600)
    expected = [a for a in (await snapshot(full))["anomalies"] if a["started_at"] >= emit_from]
    assert [a["started_at"] for a in expected] == [at(stop - 300)]

    caught_up = InMemoryDerivedStore()
    for row in await full.stops(7, at(-1000), at(10_000), True, 100):
        await caught_up.upsert_stop(row)
    await run_catch_up(ewma_only, store, caught_up)

    assert (await snapshot(caught_up))["anomalies"] == expected


async def test_catch_up_applies_a_late_alarm_stored_for_a_stop_before_the_latest_one(
    template, store, derived, replay_settings
):
    """The latest stop is at 1000, so 10 min before it is 400: a late alarm for the stop at 0 is
    older than that, but its stop can still be revised (the alarm window reaches back 29 min from
    the newest data)."""
    await store.write(
        [packml(6, -100), packml(2, 0), packml(6, 45), packml(2, 1000), packml(6, 1060)]
        + [batch(point("x", 1.0, at(1100)))]
    )
    await recompute(
        replay_settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(2000)
    )
    await store.write([alarm(51176, at(-3))])  # stored after rca-detect wrote the stop at 0

    await run_catch_up(template, store, derived)

    reference = InMemoryDerivedStore()
    await recompute(
        replay_settings, template, store, reference, InMemoryWriterLock(), 7, at(-200), at(2000)
    )
    expected = await snapshot(reference)
    assert expected["stops"][0]["alarm_count"] == 1
    assert await snapshot(derived) == expected


async def restart_leaves_rows_unchanged(template, store, derived, settings, events, *, end: float):
    """The rows rca-detect wrote live (a recompute of the events stands in for them) must be the
    same after a restart: a catch-up over the stored events. Returns the replay start used."""
    await store.write(events)
    await recompute(
        settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(end + 10_000)
    )
    before = await snapshot(derived)
    assert before["incidents"]

    await run_catch_up(template, store, derived)

    assert await snapshot(derived) == before
    emit_from = await detect_replay._emit_start(store, derived, 7)
    return emit_from - detect_replay.PRE_ROLL


async def test_a_restart_inside_a_stored_stop_of_an_earlier_incident_changes_no_row(
    template, store, derived, replay_settings
):
    """The replay starts (emit start minus the 2-h pre-roll) in the middle of the stop 600..800 of
    an earlier incident, while a later resolved incident is the stacker's latest at the emit
    start: the truncated stop the replay re-derives must not join that later incident."""
    events = [
        packml(6, -100),
        packml(2, 600),
        packml(2, 710),  # the PLC repeats its state, so the replay window knows it
        packml(2, 750),
        packml(6, 800),
        packml(2, 7850),  # the later incident: its stop spans the emit start (7900)
        packml(6, 7960),
        packml(2, 8500),  # the latest stored stop: a short one
        packml(6, 8510),
        batch(point("x", 1.0, at(10_000))),
    ]

    replay_start = await restart_leaves_rows_unchanged(
        template, store, derived, replay_settings, events, end=10_000
    )

    assert at(600) < replay_start < at(800)


async def test_catch_up_starts_at_the_start_of_a_stored_stop_that_spans_the_pre_roll_start(
    template, derived, replay_settings
):
    """So the detector derives that stop with its real start and id, not a truncated copy."""

    class Recording(InMemoryStore):
        ranges: list = []

        async def iter_events(self, stackers, start, end):
            self.ranges.append(start)
            async for event in super().iter_events(stackers, start, end):
                yield event

    store = Recording(template)
    await store.write(
        [packml(6, -100), packml(2, 600), packml(2, 710), packml(6, 800)]
        + [packml(2, 7850), packml(6, 7960), packml(2, 8500), packml(6, 8510)]
        + [batch(point("x", 1.0, at(10_000)))]
    )
    await recompute(
        replay_settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(20_000)
    )
    store.ranges.clear()
    emit_from = await detect_replay._emit_start(store, derived, 7)
    assert at(600) < emit_from - detect_replay.PRE_ROLL < at(800)

    await run_catch_up(template, store, derived)

    assert store.ranges == [at(600)]


async def test_recompute_whose_pre_roll_starts_inside_a_2_hour_stop_leaves_no_dangling_link(
    template, store, derived, replay_settings
):
    """The pre-roll start (8000 - 2 h = 800) falls inside the stored stop 700..7950; a stop at 8010
    (after the recomputed range) belongs to its incident. A truncated copy of the long stop must not
    take that stop into a group that is never written."""
    events = [packml(6, -100), packml(2, 700)]
    events += [packml(2, t) for t in range(760, 7950, 60)]
    events += [packml(6, 7950), packml(2, 8010), packml(2, 8040), packml(6, 8070)]
    events.append(batch(point("x", 1.0, at(10_000))))
    await store.write(events)
    lock = InMemoryWriterLock()
    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(20_000))
    full = await snapshot(derived)
    [incident] = full["incidents"]
    assert incident["stop_count"] == 2
    assert [s["incident_id"] for s in full["stops"]] == [incident["id"]] * 2

    await recompute(replay_settings, template, store, derived, lock, 7, at(8000), at(20_000))

    assert await snapshot(derived) == full


async def test_a_stop_that_happened_while_down_joins_a_long_incident_the_replay_starts_inside_of(
    template, store, derived, replay_settings
):
    """An incident longer than the pre-roll (80 stops of a minute, every 110 s) is the stacker's
    latest at the emit start, and one of its stops spans the replay start. A stop 50 s after its
    last one that rca-detect missed while it was down must extend it, as the live run would have."""

    def cycle(k: int) -> list:
        start = 110 * k + 7
        return [*(packml(2, start + s) for s in range(0, 60, 5)), packml(6, start + 60)]

    stored = [packml(6, -100), *(e for k in range(80) for e in cycle(k)), packml(6, 8800)]
    missed = [*cycle(80), batch(point("x", 1.0, at(12_000)))]
    lock = InMemoryWriterLock()
    await store.write(stored)
    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(20_000))
    [before] = await all_incidents(derived)
    assert (before.stop_count, before.status) == (80, "open")
    assert (before.ended_at - before.started_at).total_seconds() > 130 * 60
    await store.write(missed)
    replay_start = await detect_replay._emit_start(store, derived, 7) - detect_replay.PRE_ROLL
    spanning = [
        s
        for s in await derived.stops(7, at(-1e6), at(1e6), True, 1000)
        if s.started_at < replay_start < s.ended_at
    ]
    assert len(spanning) == 1 and (spanning[0].ended_at - replay_start).total_seconds() >= 30

    await run_catch_up(template, store, derived)

    reference = InMemoryDerivedStore()
    await recompute(replay_settings, template, store, reference, lock, 7, at(-200), at(20_000))
    expected = await snapshot(reference)
    assert [i["stop_count"] for i in expected["incidents"]] == [81]
    assert await snapshot(derived) == expected


async def test_catch_up_keeps_an_incident_that_started_before_the_replay_window(
    template, store, derived, replay_settings
):
    await store.write(stop_events(26))
    await recompute(
        replay_settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(3000)
    )
    [incident] = await all_incidents(derived)
    assert incident.stop_count == 26 and incident.started_at == at(0)

    await run_catch_up(template, store, derived)

    # the replay starts at 100 s: without the stored incident, later stops form a second one
    assert unstamped(await all_incidents(derived)) == unstamped([incident])
    assert len(await derived.stops_for_incident(incident.id)) == 26


async def test_recompute_keeps_dismissals_by_first_stop(template, store, derived, replay_settings):
    await store.write(scripted_fault())
    lock = InMemoryWriterLock()
    first = await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))
    [incident] = await all_incidents(derived)
    await derived.dismiss(incident.id, "Ada", "sub-1", "false alarm", at(60))
    dismissed = (await all_incidents(derived))[0]

    report = await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))

    [again] = await all_incidents(derived)
    assert again.id == incident.id and again.status == "dismissed"
    assert (again.dismissed_by, again.dismiss_reason) == ("Ada", "false alarm")
    assert again.dismissed_at == dismissed.dismissed_at
    assert (first.stops, first.incidents) == (1, 1) and first.anomalies >= 1
    assert report == RecomputeReport(1, 0, 1, first.anomalies, 1, 0)
    assert (report.dismissals_kept, report.dismissals_dropped) == (1, 0)
    assert not lock.held


async def test_recompute_does_not_split_a_dismissed_incident_in_two(
    template, store, derived, replay_settings
):
    await store.write(stop_events(2))  # stops at 0 and 100 merge into one incident
    lock = InMemoryWriterLock()
    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(400))
    [incident] = await all_incidents(derived)
    assert incident.stop_count == 2
    await derived.dismiss(incident.id, "Ada", "sub-1", "known", at(150))

    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(400))

    [again] = await all_incidents(derived)
    assert again.status == "dismissed" and again.stop_count == 2
    assert len(await derived.stops_for_incident(again.id)) == 2


async def test_recompute_drops_a_dismissal_whose_events_are_gone(
    template, store, derived, replay_settings
):
    await store.write(scripted_fault())
    lock = InMemoryWriterLock()
    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))
    [incident] = await all_incidents(derived)
    await derived.dismiss(incident.id, "Ada", "sub-1", "known", at(60))
    await store.drop_raw_before(at(1000))  # retention removed the events the stop came from

    report = await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))

    assert (report.dismissals_kept, report.dismissals_dropped) == (0, 1)
    assert await all_incidents(derived) == []


async def test_recompute_rewrites_the_stop_of_a_dismissed_incident_that_is_still_running(
    template, store, derived, replay_settings
):
    await store.write([packml(6, -100), packml(2, 0), batch(point("x", 1.0, at(80)))])
    lock = InMemoryWriterLock()
    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))
    [incident] = await all_incidents(derived)
    assert incident.ended_at is None
    await derived.dismiss(incident.id, "Ada", "sub-1", "known", at(60))

    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))

    [again] = await all_incidents(derived)
    assert again.status == "dismissed"
    [stop] = await derived.stops_for_incident(incident.id)
    assert stop.started_at == at(0) and stop.ended_at is None


async def test_recompute_only_touches_its_range(template, store, derived, replay_settings):
    await store.write(stop_events(1) + [packml(2, 1000), packml(6, 1060)])
    lock = InMemoryWriterLock()
    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(2000))
    before = await all_incidents(derived)
    assert len(before) == 2

    report = await recompute(replay_settings, template, store, derived, lock, 7, at(900), at(2000))

    assert report.incidents == 1
    assert unstamped(await all_incidents(derived)) == unstamped(before)


async def test_a_failing_event_is_counted_and_skipped_while_catching_up(
    template, store, derived, monkeypatch
):
    await store.write(scripted_fault())
    pipeline = new_pipeline(template)
    fail_once(monkeypatch, pipeline, "feed")

    async def write(changes: DerivedChanges) -> None:
        await store_changes(derived, changes)

    with capture_logs() as logs:
        result = await catch_up(pipeline, store, derived, pipeline.stackers, LATER, write)

    assert (result.events, result.errors) == (len(scripted_fault()), 1)
    assert len(await all_incidents(derived)) == 1
    [failed] = [e for e in logs if e["event"] == "detect_event_failed"]
    assert failed["at"] and "bad event" in failed["error"]


async def test_recompute_reports_the_events_it_had_to_skip(
    template, store, derived, replay_settings, monkeypatch
):
    await store.write(scripted_fault())
    fail_once(monkeypatch, DetectPipeline, "feed", on_call=3)

    report = await recompute(
        replay_settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(300)
    )

    assert report.event_errors == 1 and report.incidents == 1


async def test_hitting_the_stored_stops_limit_is_logged(
    template, store, derived, replay_settings, monkeypatch
):
    await store.write(stop_events(3))
    await recompute(
        replay_settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(1000)
    )
    monkeypatch.setattr(detect_replay, "STORED_STOPS_LIMIT", 2)

    with capture_logs() as logs:
        await run_catch_up(template, store, derived)

    [warning] = [e for e in logs if e["event"] == "stored_stops_limit_hit"]
    assert warning["limit"] == 2 and warning["stacker"] == 7
