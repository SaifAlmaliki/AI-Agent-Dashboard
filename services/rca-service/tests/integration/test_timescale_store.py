import pytest
from sqlalchemy import text
from tests.unit.test_store_contract import *  # noqa: F403  (reuse the contract tests)

from rca.core.db import create_engine
from rca.ingest.timescale import TimescaleStore

pytestmark = pytest.mark.integration

TABLES = ("twin.tag_points", "twin.alarm_events", "twin.mode_events", "twin.tag_names")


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


async def test_migration_creates_hypertables_and_retention(engine):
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
        retention = {
            r[0]: r[1]
            for r in await conn.execute(
                text(
                    "SELECT hypertable_name, config->>'drop_after' "
                    "FROM timescaledb_information.jobs "
                    "WHERE proc_name = 'policy_retention' AND hypertable_schema = 'twin'"
                )
            )
        }
    assert {"tag_points", "alarm_events", "mode_events"} <= hypertables
    assert retention["tag_points"] == "14 days"
    assert retention["alarm_events"] == "14 days"
    assert retention["mode_events"] == "14 days"
