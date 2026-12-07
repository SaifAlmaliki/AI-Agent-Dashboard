import pytest
from sqlalchemy import text
from tests.unit.test_store_contract import *  # noqa: F403  (reuse the contract tests)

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
