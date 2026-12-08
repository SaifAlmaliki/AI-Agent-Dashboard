from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from tests.fixtures.builders import T0

from rca.core.models import Anomaly, Incident, Stop, anomaly_id, incident_id, stop_id
from rca.ingest.derived import (
    AlreadyDismissed,
    DeleteCounts,
    DerivedStore,
    IncidentNotFound,
)
from rca.ingest.derived_memory import InMemoryDerivedStore

DAY = timedelta(days=1)
EVERYTHING = (T0 - 60 * DAY, T0 + 60 * DAY)


def minutes(n: float) -> timedelta:
    return timedelta(minutes=n)


def stop(started_at: datetime = T0, stacker: int = 7, **over) -> Stop:
    fields = {
        "id": stop_id(stacker, started_at),
        "stacker": stacker,
        "started_at": started_at,
        "packml_state": 2,
        "packml_mode": 1,
        "source": "replay",
    }
    return Stop(**{**fields, **over})


def inc(started_at: datetime = T0, stacker: int = 7, **over) -> Incident:
    fields = {
        "id": incident_id(stacker, started_at),
        "stacker": stacker,
        "title": "Stop on stacker 7",
        "started_at": started_at,
        "ended_at": None,
        "downtime_s": 0.0,
        "stop_count": 1,
        "manual": False,
        "status": "open",
        "source": "replay",
    }
    return Incident(**{**fields, **over})


def anomaly(
    started_at: datetime = T0,
    stacker: int = 7,
    tag: str = "c_stacking_separator_tension",
    detector: str = "zscore",
    **over,
) -> Anomaly:
    fields = {
        "id": anomaly_id(stacker, tag, detector, started_at),
        "stacker": stacker,
        "asset_path": f"de.sz/cp/stacking/{stacker}/C",
        "tag": tag,
        "detector": detector,
        "started_at": started_at,
        "peak": 18.5,
        "score": 5.2,
        "direction": "high",
        "source": "replay",
    }
    return Anomaly(**{**fields, **over})


@pytest.fixture
async def derived():
    yield InMemoryDerivedStore()


def test_in_memory_derived_store_satisfies_protocol():
    assert isinstance(InMemoryDerivedStore(), DerivedStore)


async def test_ping_is_true_for_a_healthy_store(derived):
    assert await derived.ping() is True


async def test_upsert_stop_is_idempotent(derived):
    await derived.upsert_stop(stop())
    await derived.upsert_stop(stop(ended_at=T0 + minutes(2), duration_s=120.0))
    found = await derived.stops(7, *EVERYTHING, True, 10)
    assert len(found) == 1
    assert found[0].ended_at == T0 + minutes(2) and found[0].duration_s == 120.0


async def test_a_stop_upsert_without_an_incident_keeps_the_stored_link(derived):
    incident = incident_id(7, T0)
    await derived.upsert_stop(stop(incident_id=incident))
    await derived.upsert_stop(stop(ended_at=T0 + minutes(2), duration_s=120.0, first_alarm="x"))
    (found,) = await derived.stops(7, *EVERYTHING, True, 10)
    assert found.incident_id == incident
    assert found.ended_at == T0 + minutes(2) and found.first_alarm == "x"


async def test_a_stop_upsert_with_an_incident_replaces_the_stored_link(derived):
    await derived.upsert_stop(stop())
    await derived.upsert_stop(stop(incident_id=incident_id(7, T0)))
    other = incident_id(7, T0 - minutes(1))
    await derived.upsert_stop(stop(incident_id=other))
    (found,) = await derived.stops(7, *EVERYTHING, True, 10)
    assert found.incident_id == other


async def test_stops_window_short_filter_and_order(derived):
    await derived.upsert_stop(stop(T0))
    await derived.upsert_stop(stop(T0 + minutes(5), short=True))
    await derived.upsert_stop(stop(T0 + minutes(10), data_gap=True, first_alarm="alert 7"))
    await derived.upsert_stop(stop(T0 + minutes(20), stacker=8))
    await derived.upsert_stop(stop(T0 + minutes(60)))

    window = (T0, T0 + minutes(60))
    newest = await derived.stops(7, *window, True, 10)
    assert [s.started_at for s in newest] == [T0 + minutes(10), T0 + minutes(5), T0]
    assert newest[0].data_gap and newest[0].first_alarm == "alert 7"
    assert [s.started_at for s in await derived.stops(7, *window, False, 10)] == [
        T0 + minutes(10),
        T0,
    ]
    assert len(await derived.stops(None, *window, True, 10)) == 4
    assert len(await derived.stops(7, *window, True, 2)) == 2


async def test_stops_for_incident_are_oldest_first(derived):
    incident = incident_id(7, T0)
    await derived.upsert_stop(stop(T0 + minutes(3), incident_id=incident))
    await derived.upsert_stop(stop(T0, incident_id=incident))
    await derived.upsert_stop(stop(T0 + minutes(1), incident_id=uuid4()))
    assert [s.started_at for s in await derived.stops_for_incident(incident)] == [
        T0,
        T0 + minutes(3),
    ]
    assert await derived.stops_for_incident(uuid4()) == []


async def test_upsert_incident_returns_stored_row_with_timestamps(derived):
    stored = await derived.upsert_incident(inc())
    assert stored.id == inc().id and stored.status == "open"
    now = datetime.now(UTC)
    assert stored.created_at is not None and abs(now - stored.created_at) < minutes(5)
    assert stored.updated_at is not None and abs(now - stored.updated_at) < minutes(5)
    again = await derived.upsert_incident(inc(stop_count=2, ended_at=T0 + minutes(4)))
    assert again.stop_count == 2 and again.ended_at == T0 + minutes(4)
    assert again.created_at == stored.created_at and again.updated_at >= stored.updated_at
    assert await derived.get_incident(stored.id) == again


async def test_upsert_keeps_dismissal(derived):
    first = await derived.upsert_incident(inc(status="open"))
    await derived.dismiss(first.id, "Ada Operator", "user-1", "test run", T0)
    stored = await derived.upsert_incident(inc(status="resolved", stop_count=2))
    assert stored.status == "dismissed" and stored.dismissed_by == "Ada Operator"
    assert stored.dismissed_by_sub == "user-1" and stored.dismiss_reason == "test run"
    assert stored.dismissed_at == T0 and stored.stop_count == 2
    assert await derived.get_incident(first.id) == stored


async def test_upsert_incident_inserts_a_dismissed_row_as_given(derived):
    given = inc(
        status="dismissed",
        dismissed_by="Ada Operator",
        dismissed_by_sub="user-1",
        dismissed_at=T0,
        dismiss_reason="test run",
    )
    stored = await derived.upsert_incident(given)
    assert stored.status == "dismissed" and stored.dismissed_by_sub == "user-1"
    assert (stored.dismissed_at, stored.dismiss_reason) == (T0, "test run")


async def test_dismiss_twice_raises(derived):
    stored = await derived.upsert_incident(inc())
    dismissed = await derived.dismiss(stored.id, "Ada Operator", "user-1", "test run", T0)
    assert dismissed.status == "dismissed" and dismissed.dismissed_at == T0
    assert (dismissed.dismissed_by, dismissed.dismissed_by_sub) == ("Ada Operator", "user-1")
    assert dismissed.dismiss_reason == "test run"
    with pytest.raises(AlreadyDismissed):
        await derived.dismiss(stored.id, "Bob", "user-2", "again", T0 + minutes(1))
    with pytest.raises(IncidentNotFound):
        await derived.dismiss(uuid4(), "Ada Operator", "user-1", "test run", T0)
    kept = await derived.get_incident(stored.id)
    assert kept.dismissed_by == "Ada Operator" and kept.dismiss_reason == "test run"


async def test_get_incident_unknown_is_none(derived):
    assert await derived.get_incident(uuid4()) is None


async def test_incidents_overlap_window_and_status_filter(derived):
    long_open = inc(T0 - minutes(30))
    resolved = inc(T0 + minutes(10), ended_at=T0 + minutes(12), status="resolved")
    early = inc(T0 - minutes(60), ended_at=T0 - minutes(50), status="resolved")
    later = inc(T0 + minutes(120))
    other = inc(T0 + minutes(5), stacker=8)
    for item in (long_open, resolved, early, later, other):
        await derived.upsert_incident(item)

    window = (T0, T0 + minutes(60))
    listed = await derived.incidents(7, None, *window, 10)
    assert [i.id for i in listed] == [resolved.id, long_open.id]
    assert [i.id for i in await derived.incidents(7, "open", *window, 10)] == [long_open.id]
    assert [i.id for i in await derived.incidents(7, "resolved", *window, 10)] == [resolved.id]
    assert len(await derived.incidents(None, None, *window, 10)) == 3
    assert len(await derived.incidents(7, None, *window, 1)) == 1
    before = (T0 - minutes(55), T0 - minutes(40))
    assert [i.id for i in await derived.incidents(7, None, *before, 10)] == [early.id]


async def test_incident_ending_exactly_at_window_start_overlaps(derived):
    await derived.upsert_incident(inc(T0 - minutes(10), ended_at=T0, status="resolved"))
    assert len(await derived.incidents(7, None, T0, T0 + minutes(5), 10)) == 1
    assert len(await derived.incidents(7, None, T0 - minutes(30), T0 - minutes(10), 10)) == 0


async def test_stop_spanning_is_the_stop_that_is_running_at_an_instant(derived):
    await derived.upsert_stop(stop(T0, ended_at=T0 + minutes(10), duration_s=600.0))
    await derived.upsert_stop(stop(T0 + minutes(30)))  # still running
    await derived.upsert_stop(stop(T0 + minutes(5), stacker=8))

    def start_of(found):
        return None if found is None else found.started_at

    assert start_of(await derived.stop_spanning(7, T0 + minutes(5))) == T0
    assert await derived.stop_spanning(7, T0) is None  # it starts there, it does not span it
    assert await derived.stop_spanning(7, T0 + minutes(10)) is None  # it has ended
    assert await derived.stop_spanning(7, T0 + minutes(20)) is None
    assert start_of(await derived.stop_spanning(7, T0 + minutes(500))) == T0 + minutes(30)
    assert start_of(await derived.stop_spanning(8, T0 + minutes(6))) == T0 + minutes(5)
    assert await derived.stop_spanning(9, T0 + minutes(6)) is None


async def test_latest_stop_start_and_latest_incident(derived):
    assert await derived.latest_stop_start(7) is None
    assert await derived.latest_incident(7, T0 + DAY) is None
    await derived.upsert_stop(stop(T0))
    await derived.upsert_stop(stop(T0 + minutes(30)))
    await derived.upsert_stop(stop(T0 + minutes(90), stacker=8))
    assert await derived.latest_stop_start(7) == T0 + minutes(30)

    first, second = inc(T0, status="resolved"), inc(T0 + minutes(30))
    await derived.upsert_incident(first)
    await derived.upsert_incident(second)
    await derived.upsert_incident(inc(T0 + minutes(90), stacker=8))
    latest = await derived.latest_incident(7, T0 + minutes(31))
    assert latest is not None and latest.id == second.id
    latest = await derived.latest_incident(7, T0 + minutes(30))
    assert latest is not None and latest.id == first.id
    assert await derived.latest_incident(7, T0) is None


async def test_dismissed_in_window(derived):
    kept = await derived.upsert_incident(inc(T0))
    other = await derived.upsert_incident(inc(T0 + minutes(10)))
    await derived.upsert_incident(inc(T0 + minutes(20)))
    await derived.upsert_incident(inc(T0 + minutes(5), stacker=8))
    await derived.dismiss(kept.id, "Ada", "user-1", "test run", T0)
    await derived.dismiss(other.id, "Ada", "user-1", "test run", T0)
    listed = await derived.dismissed(7, T0, T0 + minutes(10))
    assert [i.id for i in listed] == [kept.id]
    assert len(await derived.dismissed(7, T0, T0 + minutes(11))) == 2


async def test_upsert_anomaly_is_idempotent(derived):
    await derived.upsert_anomaly(anomaly())
    await derived.upsert_anomaly(anomaly(ended_at=T0 + minutes(1), peak=20.0, score=6.0))
    (found,) = await derived.anomalies(7, *EVERYTHING, 10)
    assert found.ended_at == T0 + minutes(1) and found.peak == 20.0 and found.score == 6.0
    await derived.upsert_anomaly(anomaly(detector="ewma"))
    assert len(await derived.anomalies(7, *EVERYTHING, 10)) == 2


async def test_anomalies_filter_by_tags(derived):
    await derived.upsert_anomaly(anomaly(T0, tag="a"))
    await derived.upsert_anomaly(anomaly(T0 + minutes(1), tag="b"))
    await derived.upsert_anomaly(anomaly(T0 + minutes(2), tag="c"))
    await derived.upsert_anomaly(anomaly(T0 + minutes(3), tag="a", stacker=8))
    assert [a.tag for a in await derived.anomalies(7, *EVERYTHING, 10)] == ["c", "b", "a"]
    only_a_and_c = await derived.anomalies(7, *EVERYTHING, 10, tags=["a", "c"])
    assert [a.tag for a in only_a_and_c] == ["c", "a"]
    only_a = await derived.anomalies(None, *EVERYTHING, 10, tags=["a"])
    assert [a.stacker for a in only_a] == [8, 7]
    assert await derived.anomalies(7, *EVERYTHING, 10, tags=[]) == []
    assert len(await derived.anomalies(7, *EVERYTHING, 2)) == 2


async def test_anomalies_oldest_first_keeps_the_start_of_the_window(derived):
    for index, tag in enumerate("abcd"):
        await derived.upsert_anomaly(anomaly(T0 + minutes(index), tag=tag))

    everything = await derived.anomalies(7, *EVERYTHING, 10, oldest_first=True)
    first_two = await derived.anomalies(7, *EVERYTHING, 2, oldest_first=True)

    assert [a.tag for a in everything] == ["a", "b", "c", "d"]
    assert [a.tag for a in first_two] == ["a", "b"]
    assert [a.tag for a in await derived.anomalies(7, *EVERYTHING, 2)] == ["d", "c"]


async def test_anomalies_overlap_window(derived):
    await derived.upsert_anomaly(anomaly(T0 - minutes(10), tag="open"))
    await derived.upsert_anomaly(anomaly(T0 - minutes(10), tag="closed", ended_at=T0 - minutes(5)))
    await derived.upsert_anomaly(anomaly(T0 + minutes(70), tag="later"))
    found = await derived.anomalies(7, T0, T0 + minutes(60), 10)
    assert [a.tag for a in found] == ["open"]


async def seed(derived, *rows: tuple[datetime, int]) -> None:
    for when, who in rows:
        await derived.upsert_stop(stop(when, stacker=who))
        await derived.upsert_incident(inc(when, stacker=who))
        await derived.upsert_anomaly(anomaly(when, stacker=who))


async def test_delete_derived_only_window(derived):
    inside = T0 + minutes(5)
    await seed(
        derived,
        (T0 - minutes(1), 7),
        (T0, 7),
        (inside, 7),
        (T0 + minutes(10), 7),
        (inside, 8),
    )
    counts = await derived.delete_derived(7, T0, T0 + minutes(10))
    assert counts == DeleteCounts(stops=2, incidents=2, anomalies=2)
    left = [s.started_at for s in await derived.stops(7, *EVERYTHING, True, 10)]
    assert left == [T0 + minutes(10), T0 - minutes(1)]
    assert len(await derived.incidents(7, None, *EVERYTHING, 10)) == 2
    assert len(await derived.anomalies(7, *EVERYTHING, 10)) == 2
    assert len(await derived.stops(8, *EVERYTHING, True, 10)) == 1
    assert len(await derived.incidents(8, None, *EVERYTHING, 10)) == 1
    assert len(await derived.anomalies(8, *EVERYTHING, 10)) == 1


async def test_purge_before(derived):
    old, new = T0 - timedelta(days=31), T0
    await seed(derived, (old, 7), (old, 8), (new, 7))
    cutoff = T0 - timedelta(days=30)
    assert await derived.purge_before(cutoff) == DeleteCounts(stops=2, incidents=2, anomalies=2)
    assert [s.started_at for s in await derived.stops(None, *EVERYTHING, True, 10)] == [new]
    assert [i.started_at for i in await derived.incidents(None, None, *EVERYTHING, 10)] == [new]
    assert [a.started_at for a in await derived.anomalies(None, *EVERYTHING, 10)] == [new]
    assert await derived.purge_before(cutoff) == DeleteCounts(stops=0, incidents=0, anomalies=0)
