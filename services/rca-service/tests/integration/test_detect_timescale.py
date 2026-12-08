from datetime import timedelta

import pytest
from sqlalchemy import text
from tests.fixtures.stacker_events import at, batch, point, scripted_fault

from rca.core.clock import SourceClock
from rca.core.db import create_engine
from rca.core.lock import DETECT_LOCK_KEY, LockLost, WriterLock
from rca.ingest.derived_timescale import TimescaleDerivedStore
from rca.ingest.timescale import TimescaleStore
from rca.workers.detect import run_retention
from rca.workers.detect_replay import recompute

pytestmark = pytest.mark.integration

TABLES = (
    "twin.tag_points",
    "twin.alarm_events",
    "twin.mode_events",
    "twin.tag_names",
    "twin.stops",
    "twin.incidents",
    "twin.anomalies",
)
RANGE = (at(-200), at(300))


@pytest.fixture
async def engine(database):
    owner = create_engine(database.owner_url)
    async with owner.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    await owner.dispose()
    engine = create_engine(database.twin_url)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_the_lock_is_exclusive_and_free_again_after_release(engine):
    first, second = WriterLock(engine), WriterLock(engine)

    assert await first.acquire() is True
    assert await second.acquire() is False
    await first.check()
    await first.release()
    assert await second.acquire() is True
    await second.release()


async def test_the_lock_reports_a_terminated_connection(engine):
    lock, other = WriterLock(engine), WriterLock(engine)
    assert await lock.acquire() is True
    async with engine.connect() as conn:
        killed = await conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_locks "
                "WHERE locktype = 'advisory' AND classid = 0 AND objid = :key"
            ),
            {"key": DETECT_LOCK_KEY},
        )
        assert killed.scalar() is True

    with pytest.raises(LockLost):
        await lock.check()
    assert await other.acquire() is True  # the server freed the lock with the connection
    await other.release()
    await lock.release()


async def test_recompute_rebuilds_a_range_from_stored_events(engine, template, replay_settings):
    store = TimescaleStore(engine, template)
    derived = TimescaleDerivedStore(engine)
    await store.write(scripted_fault())
    lock = WriterLock(engine)

    report = await recompute(replay_settings, template, store, derived, lock, 7, *RANGE)
    again = await recompute(replay_settings, template, store, derived, lock, 7, *RANGE)

    [incident] = await derived.incidents(7, None, *RANGE, 10)
    [stop] = await derived.stops_for_incident(incident.id)
    assert stop.started_at == at(0) and incident.ended_at == at(45)
    assert (report.stops, report.incidents) == (1, 1) and again == report
    assert report.anomalies == len(await derived.anomalies(7, *RANGE, 10)) >= 1
    free = WriterLock(engine)  # recompute released the lock
    assert await free.acquire()
    await free.release()


async def test_retention_runs_as_the_service_login(engine):
    store, derived = TimescaleStore(engine), TimescaleDerivedStore(engine)
    old, new = at(0) - timedelta(days=60), at(0)
    await store.write([batch(point("x", 1.0, old)), batch(point("x", 2.0, new))])
    clock = SourceClock("replay")

    assert await run_retention(store, derived, clock, 30) is False
    clock.observe(new)
    assert await run_retention(store, derived, clock, 30) is True

    left = await store.points(
        "de.sz/cp/stacking/7", ["x"], old - timedelta(days=1), new + 1 * timedelta(days=1)
    )
    assert [p.timestamp for p in left] == [new]


async def test_a_sub_range_that_cuts_a_stop_ends_up_like_the_full_range(
    engine, template, replay_settings
):
    store = TimescaleStore(engine, template)
    derived = TimescaleDerivedStore(engine)
    await store.write([*scripted_fault(), batch(point("x", 1.0, at(3000)))])
    lock = WriterLock(engine)

    await recompute(replay_settings, template, store, derived, lock, 7, *RANGE)
    full = await derived.incidents(7, None, *RANGE, 10)
    full_stops = await derived.stops(7, *RANGE, True, 10)

    await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(30))

    def comparable(rows):
        return [r.model_dump(exclude={"created_at", "updated_at"}) for r in rows]

    assert comparable(await derived.incidents(7, None, *RANGE, 10)) == comparable(full)
    assert await derived.stops(7, *RANGE, True, 10) == full_stops
    assert full[0].status == "resolved" and full[0].ended_at == at(45)
