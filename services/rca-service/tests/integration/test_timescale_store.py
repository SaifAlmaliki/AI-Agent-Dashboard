from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from tests.fixtures.builders import T0, alarm, batch, point_on
from tests.unit.test_store_contract import *  # noqa: F403  (reuse the contract tests)
from tests.unit.test_store_contract import E7, collect

from rca.core.db import create_engine
from rca.ingest.timescale import TimescaleStore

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


@pytest.fixture
async def store(database):
    # The store runs as twin_app, like the service; only the owner may TRUNCATE.
    owner = create_engine(database.owner_url)
    async with owner.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    await owner.dispose()
    engine = create_engine(database.twin_url)
    try:
        yield TimescaleStore(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def engine(database):
    engine = create_engine(database.twin_url)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_migration_creates_hypertables_and_leaves_no_retention_policy(engine):
    async with engine.connect() as conn:
        hypertables = {
            r[0]
            for r in await conn.execute(
                text(
                    "SELECT hypertable_name FROM timescaledb_information.hypertables "
                    "WHERE hypertable_schema = 'twin'"
                )
            )
        }
        policies = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM timescaledb_information.jobs "
                    "WHERE proc_name = 'policy_retention' AND hypertable_schema = 'twin'"
                )
            )
        ).scalar()
    assert {"tag_points", "alarm_events", "mode_events"} <= hypertables
    assert policies == 0


async def test_twin_app_can_drop_old_chunks(engine):
    async with engine.begin() as conn:
        await conn.execute(text("SELECT twin.drop_raw_chunks(now() - interval '30 days')"))


async def test_drop_raw_chunks_refuses_a_future_cutoff(store):
    old = datetime.now(UTC) - timedelta(days=3)
    await store.write([batch(point_on(E7, "x", 1, old))])
    with pytest.raises(DBAPIError, match="in the future"):
        await store.drop_raw_before(datetime.now(UTC) + timedelta(days=1))
    window = (old - timedelta(days=1), old + timedelta(days=1))
    assert len(await store.points(E7, ["x"], *window)) == 1


async def test_blyzk_app_cannot_call_drop_raw_chunks(database):
    app = create_engine(database.blyzk_url)
    try:
        async with app.connect() as conn:
            with pytest.raises(ProgrammingError, match="permission denied"):
                await conn.execute(text("SELECT twin.drop_raw_chunks(now() - interval '30 days')"))
    finally:
        await app.dispose()


async def test_iter_events_over_a_sparse_range_makes_few_queries(store, engine):
    first, last = T0, T0 + timedelta(days=30)
    await store.write(
        [batch(point_on(E7, "x", 1, first)), alarm(5, last), batch(point_on(E7, "x", 2, last))]
    )
    statements: list[str] = []

    def count(_conn, _cursor, statement, *_rest):
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", count)
    try:
        events = await collect(
            TimescaleStore(engine).iter_events(
                [7], T0 - timedelta(days=1), T0 + timedelta(days=200)
            )
        )
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count)

    assert [e.kind for e in events] == ["tags", "tags", "alarm"]
    assert len(statements) <= 20, f"{len(statements)} queries for 3 events"
