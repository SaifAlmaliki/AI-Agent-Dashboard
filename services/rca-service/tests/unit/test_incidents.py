from datetime import datetime
from uuid import UUID

import pytest
from structlog.testing import capture_logs
from tests.fixtures.builders import at

from rca.core.models import DerivedSource, Incident, Stop, incident_id, stop_id
from rca.core.template import StackerTemplate
from rca.detect.incidents import BuilderResult, IncidentBuilder, incident_title
from rca.detect.stops import StopChange

SOURCE: DerivedSource = "replay"


def make_stop(
    start: float,
    end: float | None = None,
    *,
    stacker: int = 7,
    manual: bool = False,
    first_alarm: str | None = None,
    alarm_count: int = 0,
) -> Stop:
    started_at = at(start)
    duration = None if end is None else end - start
    return Stop(
        id=stop_id(stacker, started_at),
        stacker=stacker,
        started_at=started_at,
        ended_at=None if end is None else at(end),
        duration_s=duration,
        packml_state=2,
        packml_mode=1,
        manual=manual,
        first_alarm=first_alarm,
        alarm_count=alarm_count,
        short=duration is not None and duration < 30,
        source=SOURCE,
    )


def stored_incident(
    start: float, end: float | None, *, status="open", stacker: int = 7, **extra
) -> Incident:
    return Incident(
        id=incident_id(stacker, at(start)),
        stacker=stacker,
        title="Stop on stacker 07",
        started_at=at(start),
        ended_at=None if end is None else at(end),
        downtime_s=0 if end is None else end - start,
        stop_count=1,
        manual=False,
        status=status,
        source=SOURCE,
        **extra,
    )


class Rig:
    """Feeds the builder like the pipeline: a stop change, then the 5-s tick, at source time."""

    def __init__(self, builder: IncidentBuilder) -> None:
        self.builder = builder
        self.emitted: list[Incident] = []
        self.stops: dict[UUID, Stop] = {}

    def collect(self, result: BuilderResult) -> BuilderResult:
        self.emitted += result.incidents
        self.stops |= {s.id: s for s in result.stops}
        return result

    def started(self, stop: Stop, now: float | None = None) -> BuilderResult:
        return self.change("started", stop, stop.started_at if now is None else at(now))

    def updated(self, stop: Stop, now: float) -> BuilderResult:
        return self.change("updated", stop, at(now))

    def ended(self, stop: Stop, now: float | None = None) -> BuilderResult:
        assert stop.ended_at is not None
        return self.change("ended", stop, stop.ended_at if now is None else at(now))

    def change(self, kind, stop: Stop, now: datetime) -> BuilderResult:
        return self.collect(self.builder.on_stop(StopChange(kind, stop), now))

    def tick(self, seconds: float) -> BuilderResult:
        return self.collect(self.builder.tick(at(seconds)))

    def run(self, start: float, end: float) -> Stop:
        """A stop seen the way the pipeline sees it: started, ticks every 5 s, ended."""
        stop = make_stop(start, end)
        running = make_stop(start)
        self.started(running)
        second = start + 5
        while second < end:
            self.tick(second)
            second += 5
        self.ended(stop)
        return stop

    @property
    def incidents(self) -> dict[UUID, Incident]:
        return {i.id: i for i in self.emitted}

    @property
    def last(self) -> Incident:
        return self.emitted[-1]


@pytest.fixture
def builder(template: StackerTemplate) -> IncidentBuilder:
    return IncidentBuilder(template)


@pytest.fixture
def rig(builder: IncidentBuilder) -> Rig:
    return Rig(builder)


def test_short_stop_never_creates_incident(rig: Rig):
    rig.started(make_stop(0))
    rig.tick(5)
    rig.ended(make_stop(0, 10))
    rig.tick(300)
    assert rig.emitted == []
    assert rig.stops == {}


def test_incident_created_at_30s_while_running(rig: Rig):
    stop = make_stop(0)
    assert rig.started(stop).incidents == []
    assert rig.tick(29).incidents == []

    result = rig.tick(30)

    [incident] = result.incidents
    assert incident.status == "open"
    assert incident.ended_at is None
    assert incident.stop_count == 1
    assert incident.downtime_s == 30
    [linked] = result.stops
    assert linked.id == stop.id
    assert linked.incident_id == incident.id
    assert rig.tick(31).incidents == []


def test_incident_created_by_a_stop_update_on_an_event_after_30s(rig: Rig):
    rig.started(make_stop(0))
    result = rig.updated(make_stop(0, alarm_count=2), now=31)
    [incident] = result.incidents
    assert incident.id == incident_id(7, at(0))


def test_long_stop_seen_only_at_end_creates_incident(rig: Rig):
    result = rig.ended(make_stop(0, 40))

    [incident] = result.incidents
    assert incident.ended_at == at(40)
    assert incident.downtime_s == 40
    assert incident.status == "open"
    assert result.stops[0].incident_id == incident.id


def test_two_stops_90s_apart_merge(rig: Rig):
    first = rig.run(0, 40)
    second = make_stop(130, 170)
    joined = rig.started(make_stop(130))

    assert joined.stops[0].incident_id == incident_id(7, at(0))
    rig.ended(second)

    [incident] = {i.id: i for i in rig.emitted}.values()
    assert rig.last.id == incident.id == incident_id(7, first.started_at)
    assert rig.last.stop_count == 2
    assert rig.last.downtime_s == 80
    assert rig.last.ended_at == at(170)
    assert rig.last.status == "open"


def test_joining_stop_reopens_the_incident_while_it_runs(rig: Rig):
    rig.run(0, 40)
    rig.started(make_stop(130))
    assert rig.last.ended_at is None
    assert rig.last.stop_count == 2
    assert rig.last.status == "open"
    assert rig.tick(159).incidents == []
    assert rig.tick(160).incidents[0].downtime_s == 40 + 30


def test_stop_after_merge_window_opens_new_incident(rig: Rig):
    rig.run(0, 40)
    rig.tick(160)
    rig.run(201, 241)

    assert len(rig.incidents) == 2
    assert rig.incidents[incident_id(7, at(0))].stop_count == 1
    assert rig.incidents[incident_id(7, at(201))].stop_count == 1


def test_stop_exactly_at_the_merge_window_still_joins(rig: Rig):
    rig.run(0, 40)
    rig.run(160, 200)
    assert list(rig.incidents) == [incident_id(7, at(0))]


def test_short_stop_before_incident_is_not_linked(rig: Rig):
    short = make_stop(0, 10)
    rig.started(make_stop(0))
    rig.ended(short)
    rig.run(50, 100)

    assert len(rig.incidents) == 1
    assert rig.last.id == incident_id(7, at(50))
    assert rig.last.stop_count == 1
    assert short.id not in rig.stops


def test_short_stop_after_incident_merges(rig: Rig):
    rig.run(0, 40)
    short = make_stop(50, 60)
    assert rig.started(make_stop(50)).stops[0].incident_id == incident_id(7, at(0))
    rig.ended(short)

    assert rig.stops[short.id].incident_id == incident_id(7, at(0))
    assert rig.last.stop_count == 2
    assert rig.last.downtime_s == 50
    assert rig.last.ended_at == at(60)
    assert len(rig.incidents) == 1


def test_resolves_after_merge_window(rig: Rig):
    rig.run(0, 40)
    assert rig.tick(159).incidents == []
    assert rig.last.status == "open"

    [resolved] = rig.tick(160).incidents

    assert resolved.status == "resolved"
    assert resolved.ended_at == at(40)
    assert rig.tick(200).incidents == []


def test_running_incident_is_re_emitted_every_30s_with_growing_downtime(rig: Rig):
    rig.started(make_stop(0))
    rig.tick(30)
    assert rig.tick(59).incidents == []
    [at_60] = rig.tick(60).incidents
    assert at_60.downtime_s == 60
    assert rig.tick(89).incidents == []
    assert rig.tick(90).incidents[0].downtime_s == 90


def test_stop_update_while_running_does_not_re_emit_for_downtime_alone(rig: Rig):
    rig.started(make_stop(0))
    rig.tick(30)
    assert rig.updated(make_stop(0), now=35).incidents == []


def test_dismissed_incident_absorbs_nothing(rig: Rig, builder: IncidentBuilder):
    rig.run(0, 40)
    builder.mark_dismissed(incident_id(7, at(0)))

    joined = rig.started(make_stop(100))
    assert joined.incidents == []
    assert joined.stops == []
    assert rig.tick(129).incidents == []
    [new] = rig.tick(140).incidents

    assert new.id == incident_id(7, at(100))
    assert new.status == "open"
    assert new.stop_count == 1


def test_dismissed_status_is_kept_while_its_stop_keeps_running(rig: Rig, builder: IncidentBuilder):
    rig.started(make_stop(0))
    rig.tick(30)
    builder.mark_dismissed(incident_id(7, at(0)))
    rig.tick(60)
    assert rig.last.status == "dismissed"
    rig.ended(make_stop(0, 70))
    assert rig.last.status == "dismissed"
    assert rig.tick(300).incidents == []


def test_seed_dismissed_is_emitted_with_its_dismissal(rig: Rig, builder: IncidentBuilder):
    dismissed = stored_incident(
        0,
        40,
        status="dismissed",
        dismissed_by="Ada",
        dismissed_by_sub="u-1",
        dismissed_at=at(60),
        dismiss_reason="planned",
    )
    builder.seed_dismissed([dismissed])

    rig.run(0, 40)

    assert rig.last.status == "dismissed"
    assert rig.last.dismissed_by == "Ada"
    assert rig.last.dismissed_by_sub == "u-1"
    assert rig.last.dismissed_at == at(60)
    assert rig.last.dismiss_reason == "planned"
    assert rig.started(make_stop(100)).stops == []


def test_seeded_dismissed_incident_keeps_absorbing_exactly_its_own_stops(
    rig: Rig, builder: IncidentBuilder
):
    first, second = make_stop(0, 40), make_stop(100, 140)
    dismissed = stored_incident(
        0,
        140,
        status="dismissed",
        dismissed_by="Ada",
        dismissed_by_sub="u-1",
        dismissed_at=at(150),
        dismiss_reason="planned",
    ).model_copy(update={"stop_count": 2})
    builder.seed(dismissed, [first, second])

    rig.started(make_stop(0))
    rig.ended(first)
    rig.started(make_stop(100))
    rig.ended(second)

    assert set(rig.incidents) == {incident_id(7, at(0))}
    assert rig.last.status == "dismissed"
    assert rig.last.stop_count == 2
    assert rig.last.dismissed_by == "Ada"
    assert rig.stops[second.id].incident_id == incident_id(7, at(0))

    later = rig.started(make_stop(200))
    assert later.stops == []
    [new] = rig.tick(230).incidents
    assert new.id == incident_id(7, at(200))
    assert new.status == "open"


def test_seed_twice_replaces_the_group(rig: Rig, builder: IncidentBuilder):
    stop = make_stop(0, 40)
    builder.seed(stored_incident(0, 40), [stop])
    builder.seed(stored_incident(0, 40), [stop])

    assert len(builder._groups[7]) == 1
    [resolved] = rig.tick(160).incidents
    assert resolved.status == "resolved"
    builder.release(stop.id)
    assert builder._groups[7] == []
    assert builder._by_incident == {} and builder._by_stop == {}


def test_a_group_is_forgotten_when_the_detector_has_released_all_of_its_stops(
    rig: Rig, builder: IncidentBuilder
):
    first = rig.run(0, 40)
    second = rig.run(100, 140)
    assert len(rig.incidents) == 1

    builder.release(first.id)
    assert builder._by_incident  # the second stop can still be revised

    builder.release(second.id)
    assert builder._by_incident == {} and builder._by_stop == {}


def test_releasing_a_stop_that_joined_no_group_is_harmless(rig: Rig, builder: IncidentBuilder):
    rig.run(0, 40)
    builder.release(stop_id(7, at(5000)))
    assert len(builder._by_incident) == 1


def test_time_alone_never_forgets_a_group(rig: Rig, builder: IncidentBuilder):
    rig.run(0, 40)
    rig.tick(160)
    rig.tick(40 + 100_000)
    assert len(builder._by_incident) == 1


def test_a_seeded_stop_that_comes_out_unchanged_is_not_emitted(rig: Rig, builder: IncidentBuilder):
    stop = make_stop(0, 40)
    builder.seed(stored_incident(0, 40), [stop])

    result = rig.ended(stop)

    assert result.stops == [] and result.incidents == []


def test_a_rewrite_seed_emits_stop_and_incident_once_even_when_unchanged(
    rig: Rig, builder: IncidentBuilder
):
    stop = make_stop(0, 40)
    builder.seed(stored_incident(0, 40), [stop], rewrite=True)

    first = rig.ended(stop)
    again = rig.ended(stop)

    assert [s.id for s in first.stops] == [stop.id]
    assert [i.id for i in first.incidents] == [incident_id(7, stop.started_at)]
    assert again.stops == [] and again.incidents == []


def test_a_rewrite_seed_that_is_never_replayed_emits_nothing(rig: Rig, builder: IncidentBuilder):
    builder.seed(stored_incident(0, 40), [make_stop(0, 40)], rewrite=True)

    assert rig.tick(60).incidents == []
    assert builder._rewrite == {incident_id(7, at(0)), stop_id(7, at(0))}


def test_seed_without_stops_is_skipped_with_a_warning(rig: Rig, builder: IncidentBuilder):
    with capture_logs() as logs:
        builder.seed(stored_incident(0, 40), [])

    assert [e["event"] for e in logs] == ["incident_seed_skipped"]
    assert logs[0]["log_level"] == "warning"
    rig.run(100, 140)  # within the merge window of the skipped incident, which it cannot join
    assert rig.last.id == incident_id(7, at(100))


def test_forgotten_incident_drops_its_dismissal(rig: Rig, builder: IncidentBuilder):
    stop = rig.run(0, 40)
    builder.mark_dismissed(incident_id(7, at(0)))
    rig.tick(160)
    assert builder._dismissal
    builder.release(stop.id)
    assert builder._dismissal == {}


def test_dismissal_without_a_group_expires_after_a_day(rig: Rig, builder: IncidentBuilder):
    builder.seed_dismissed([stored_incident(0, 40, status="dismissed")])
    rig.tick(10)
    assert builder._dismissal
    rig.tick(10 + 86_399)
    assert builder._dismissal
    rig.tick(10 + 86_400)
    assert builder._dismissal == {}


def test_incident_id_is_first_stop_identity(rig: Rig):
    rig.run(0, 40)
    rig.run(100, 140)
    assert rig.last.id == incident_id(7, at(0))


def test_incident_id_ignores_how_late_it_is_created(rig: Rig):
    rig.started(make_stop(0))
    [incident] = rig.tick(45).incidents
    assert incident.id == incident_id(7, at(0))
    assert incident.started_at == at(0)
    assert incident.downtime_s == 45


def test_title_follows_the_first_stops_first_alarm(rig: Rig):
    text = "A/Robot system failure/GVL_G.Alm_Motor000"
    rig.started(make_stop(0))
    rig.tick(30)
    assert rig.last.title == "Stop on stacker 07"

    rig.updated(make_stop(0, first_alarm=text, alarm_count=1), now=35)
    assert rig.last.title == "A/Robot system failure"

    rig.ended(make_stop(0, 40, first_alarm=text, alarm_count=1))
    rig.run(100, 140)
    assert rig.last.title == "A/Robot system failure"


def test_title_ignores_later_stops(rig: Rig):
    rig.started(make_stop(0))
    rig.tick(30)
    rig.ended(make_stop(0, 40))
    stop = make_stop(100, 140, first_alarm="other alarm")
    rig.started(make_stop(100, first_alarm="other alarm"))
    rig.ended(stop)
    assert rig.last.title == "Stop on stacker 07"


def test_manual_and_source_follow_the_stops(rig: Rig):
    rig.started(make_stop(0))
    rig.tick(30)
    assert rig.last.manual is False
    rig.ended(make_stop(0, 40))
    rig.started(make_stop(100))
    rig.ended(make_stop(100, 140, manual=True))
    assert rig.last.manual is True
    assert rig.last.source == SOURCE


def test_stackers_do_not_merge_into_each_other(rig: Rig):
    rig.run(0, 40)
    other = make_stop(50, 90, stacker=8)
    rig.started(make_stop(50, stacker=8))
    rig.ended(other)
    assert len(rig.incidents) == 2
    assert rig.last.id == incident_id(8, at(50))


def test_late_alarm_revises_an_ended_stop_without_reopening(rig: Rig):
    text = "A/Robot system failure/GVL_G.Alm_Motor000"
    rig.run(0, 40)
    assert rig.last.title == "Stop on stacker 07"

    result = rig.updated(make_stop(0, 40, first_alarm=text, alarm_count=1), now=45)

    [revised] = result.incidents
    assert revised.title == "A/Robot system failure"
    assert revised.status == "open"
    assert revised.ended_at == at(40)
    assert revised.stop_count == 1
    assert revised.downtime_s == 40
    [stop] = result.stops
    assert stop.incident_id == revised.id
    assert stop.first_alarm == text
    assert stop.alarm_count == 1


def test_late_alarm_that_changes_nothing_visible_emits_no_incident(rig: Rig):
    rig.run(0, 40)
    rig.updated(make_stop(0, 40, first_alarm="first/GVL_x", alarm_count=1), now=45)
    result = rig.updated(make_stop(0, 40, first_alarm="first/GVL_x", alarm_count=2), now=50)

    assert result.incidents == []
    assert [s.alarm_count for s in result.stops] == [2]


def test_late_alarm_never_changes_status_or_merges(rig: Rig):
    rig.run(0, 40)
    rig.tick(160)
    assert rig.last.status == "resolved"
    emitted = len(rig.emitted)

    result = rig.updated(make_stop(0, 40, first_alarm="late/GVL_x", alarm_count=1), now=165)

    assert result.incidents[0].status == "resolved"
    assert result.incidents[0].ended_at == at(40)
    assert result.incidents[0].title == "late"
    assert len(rig.emitted) == emitted + 1
    assert len(rig.incidents) == 1


def test_a_resolved_incident_stays_revisable_until_the_detector_releases_its_stop(
    rig: Rig, builder: IncidentBuilder
):
    stop = rig.run(0, 40)
    rig.tick(160)
    assert rig.last.status == "resolved"
    rig.tick(40 + 10_000)
    revised = rig.updated(make_stop(0, 40, first_alarm="late/GVL_x", alarm_count=1), now=10_040)
    assert [i.title for i in revised.incidents] == ["late"]

    builder.release(stop.id)
    gone = rig.updated(make_stop(0, 40, first_alarm="later/GVL_x", alarm_count=2), now=10_050)

    assert gone.incidents == []


def test_late_alarm_on_a_later_stop_keeps_the_title_of_the_first(rig: Rig):
    rig.run(0, 40)
    rig.started(make_stop(100))
    rig.ended(make_stop(100, 140))

    result = rig.updated(make_stop(100, 140, first_alarm="late/GVL_x", alarm_count=1), now=145)

    assert result.incidents == []
    assert rig.last.title == "Stop on stacker 07"
    assert result.stops[0].incident_id == incident_id(7, at(0))


def test_late_alarm_on_a_stop_that_never_joined_is_ignored(rig: Rig):
    rig.started(make_stop(0))
    rig.ended(make_stop(0, 10))
    result = rig.updated(make_stop(0, 10, first_alarm="late/GVL_x", alarm_count=1), now=15)
    assert result.incidents == []
    assert result.stops == []
    assert rig.emitted == []


def test_revision_after_the_incident_was_forgotten_is_ignored(rig: Rig, builder: IncidentBuilder):
    stop = rig.run(0, 40)
    rig.tick(160)
    builder.release(stop.id)
    result = rig.updated(make_stop(0, 40, first_alarm="late/GVL_x", alarm_count=1), now=1790)
    assert result.incidents == []
    assert result.stops == []


def test_seeded_incident_is_extended_and_resolved(rig: Rig, builder: IncidentBuilder):
    first = make_stop(0, 40)
    builder.seed(stored_incident(0, 40), [first])

    rig.started(make_stop(100))
    rig.ended(make_stop(100, 120))
    assert rig.last.id == incident_id(7, at(0))
    assert rig.last.stop_count == 2
    assert rig.last.downtime_s == 60
    assert rig.tick(240).incidents[0].status == "resolved"


def test_seeded_running_stop_updates_its_incident(rig: Rig, builder: IncidentBuilder):
    running = make_stop(0)
    builder.seed(stored_incident(0, None), [running])
    result = rig.ended(make_stop(0, 50))
    assert result.incidents[0].ended_at == at(50)
    assert result.incidents[0].downtime_s == 50
    assert result.stops[0].incident_id == incident_id(7, at(0))


def test_a_tick_decides_each_stacker_on_its_own_time(rig: Rig, builder: IncidentBuilder):
    seven, eight = make_stop(0, stacker=7), make_stop(0, stacker=8)
    rig.started(seven)
    rig.started(eight)
    own = {7: at(29), 8: at(31)}

    result = rig.collect(builder.tick(at(500), own.__getitem__))

    assert [(i.stacker, i.started_at) for i in result.incidents] == [(8, at(0))]
    own[7] = at(30)
    result = rig.collect(builder.tick(at(500), own.__getitem__))
    assert [i.stacker for i in result.incidents] == [7]


def test_a_replayed_stop_before_a_seeded_later_incident_does_not_join_it(
    rig: Rig, builder: IncidentBuilder
):
    """Catch-up seeds incidents that start after the replay clock (the pre-roll is 2 h): a stop the
    replay re-derives from before such an incident ended is never its continuation."""
    later = make_stop(7200, 7431)
    builder.seed(stored_incident(7200, 7431, status="resolved"), [later])
    builder.on_stop(StopChange("started", make_stop(0)), at(0))
    builder.on_stop(StopChange("ended", make_stop(0, 42)), at(42))

    out = rig.collect(builder.on_stop(StopChange("ended", later), at(7431)))

    group = builder._by_incident[incident_id(7, at(7200))]
    assert list(group.stops) == [later.id]
    assert all(i.ended_at >= i.started_at and i.stop_count == 1 for i in out.incidents)


def test_a_stop_that_starts_inside_the_incident_never_joins_it_but_one_at_its_end_does(
    rig: Rig, builder: IncidentBuilder
):
    builder.seed(stored_incident(100, 140, status="resolved"), [make_stop(100, 140)])
    group = builder._by_incident[incident_id(7, at(100))]

    assert rig.started(make_stop(139)).incidents == []
    assert len(group.stops) == 1
    result = rig.started(make_stop(140, 200))

    assert [i.id for i in result.incidents] == [incident_id(7, at(100))]
    assert len(group.stops) == 2


def test_the_incident_follows_its_stops_by_start_time_not_by_insertion_order(
    builder: IncidentBuilder,
):
    first, second = make_stop(0, 40), make_stop(100, 140)
    builder.seed(stored_incident(100, 140, status="resolved"), [second])
    group = builder._by_incident[incident_id(7, at(100))]
    group.stops[first.id] = first  # inserted last

    derived = builder._derive(group, at(140), reopen=False)

    assert (derived.started_at, derived.ended_at, derived.stop_count) == (at(0), at(140), 2)


def test_a_stop_at_the_end_of_the_merge_window_reopens_a_seeded_resolved_incident(
    rig: Rig, builder: IncidentBuilder
):
    builder.seed(stored_incident(0, 40, status="resolved"), [make_stop(0, 40)])

    rig.tick(160)
    assert rig.started(make_stop(160)).incidents[0].id == incident_id(7, at(0))
    assert rig.last.status == "open"


@pytest.mark.parametrize(
    "text,title",
    [
        ("A/Robot system failure/GVL_G.Alm_Motor000", "A/Robot system failure"),
        (
            "Alarm/C stacking_camera not on / DE: Stacking - Kamera nicht on",
            "Alarm/C stacking_camera not on",
        ),
        (None, "Stop on stacker 07"),
        ("", "Stop on stacker 07"),
        ("GVL_G.Alm_Motor000", "Stop on stacker 07"),
        ("  Plain text  ", "Plain text"),
        ("Drive MODE: manual", "Drive MODE: manual"),
        ("Motor NODE: fault / DE: Fehler", "Motor NODE: fault"),
    ],
)
def test_incident_title(text, title):
    assert incident_title(text, 7) == title
