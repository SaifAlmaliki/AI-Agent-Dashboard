import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from tests.unit.test_store_contract import *  # noqa: F403  (reuse the contract tests)

from rca.core.db import create_engine
from rca.ingest.timescale import TimescaleStore

pytestmark = pytest.mark.integration

SERVICE_ROOT = Path(__file__).resolve().parents[2]
TABLES = ("tag_points", "alarm_events", "mode_events", "tag_names")


def _database_url() -> str:
    url = os.environ.get("RCA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("RCA_TEST_DATABASE_URL is not set; point it at a TimescaleDB test database")
    return url


@pytest.fixture(scope="session")
def migrated_url() -> str:
    url = _database_url()
    previous = os.environ.get("RCA_DATABASE_URL")
    os.environ["RCA_DATABASE_URL"] = url
    try:
        command.upgrade(Config(str(SERVICE_ROOT / "alembic.ini")), "head")
    finally:
        if previous is None:
            os.environ.pop("RCA_DATABASE_URL")
        else:
            os.environ["RCA_DATABASE_URL"] = previous
    return url


@pytest.fixture
async def store(migrated_url):
    engine = create_engine(migrated_url)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    try:
        yield TimescaleStore(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def engine(migrated_url):
    engine = create_engine(migrated_url)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_migration_creates_hypertables_and_retention(engine):
    async with engine.connect() as conn:
        hypertables = {
            r[0]
            for r in await conn.execute(
                text("SELECT hypertable_name FROM timescaledb_information.hypertables")
            )
        }
        retention = {
            r[0]: r[1]
            for r in await conn.execute(
                text(
                    "SELECT hypertable_name, config->>'drop_after' "
                    "FROM timescaledb_information.jobs WHERE proc_name = 'policy_retention'"
                )
            )
        }
    assert {"tag_points", "alarm_events", "mode_events"} <= hypertables
    assert retention["tag_points"] == "14 days"
    assert retention["alarm_events"] == "14 days"
    assert retention["mode_events"] == "14 days"
