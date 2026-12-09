import asyncio
from datetime import UTC, datetime

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from tests.integration.conftest import SERVICE_ROOT, upgrade

from rca.core.db import create_engine

pytestmark = pytest.mark.integration

TWIN_TABLES = {
    "tag_points",
    "alarm_events",
    "mode_events",
    "tag_names",
    "stops",
    "incidents",
    "anomalies",
}
APP_TABLES = {
    "users",
    "sessions",
    "dashboards",
    "agents",
    "agent_browsers",
    "widgets",
    "agent_schedules",
    "agent_tasks",
    "agent_messages",
    "agent_approvals",
    "ai_usage",
}

INSERT_POINT = text(
    "INSERT INTO twin.tag_points (time, asset_path, tag, quality, source, raw_key) "
    "VALUES (:time, 'de.sz/cp/stacking/7', 'schema_test', 'good', 'test', 'k')"
)
INSERT_USER = text(
    "INSERT INTO public.users (id, name, email, password_hash) "
    "VALUES ('schema-test', 'Schema Test', 'schema-test@example.com', 'x')"
)


@pytest.fixture
async def as_role(database):
    engines = []

    def connect(url: str):
        engine = create_engine(url)
        engines.append(engine)
        return engine

    yield connect
    for engine in engines:
        await engine.dispose()


async def tables_in(engine, schema: str) -> set[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_type = 'BASE TABLE'"
            ),
            {"schema": schema},
        )
        return {r[0] for r in rows}


async def test_migrations_create_both_schemas(database, as_role):
    owner = as_role(database.owner_url)
    assert TWIN_TABLES <= await tables_in(owner, "twin")
    assert APP_TABLES <= await tables_in(owner, "public")
    assert "alembic_version" in await tables_in(owner, "public")


async def versions_in(engine) -> set[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT version_num FROM public.alembic_version"))
        return {r[0] for r in rows}


def test_the_two_chains_are_independent_branches():
    config = Config(str(SERVICE_ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    assert set(script.get_heads()) == {"0004", "0007"}
    assert script.get_revision("0001").branch_labels == {"twin"}
    assert script.get_revision("0003").down_revision == "0001"
    assert script.get_revision("0004").down_revision == "0003"
    assert script.get_revision("0002").branch_labels == {"app"}
    assert script.get_revision("0002").down_revision is None
    assert script.get_revision("0005").down_revision == "0002"
    assert script.get_revision("0006").down_revision == "0005"
    assert script.get_revision("0007").down_revision == "0006"


async def test_upgrade_heads_leaves_both_branches_at_head(database, as_role):
    owner = as_role(database.owner_url)
    assert await versions_in(owner) == {"0004", "0007"}
    await asyncio.to_thread(upgrade, database.owner_url, "heads")  # nothing left to do
    assert await versions_in(owner) == {"0004", "0007"}


async def test_hypertables_use_one_day_chunks(database, as_role):
    owner = as_role(database.owner_url)
    async with owner.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT hypertable_name, time_interval FROM timescaledb_information.dimensions "
                "WHERE hypertable_schema = 'twin'"
            )
        )
        intervals = {r[0]: r[1] for r in rows}
    assert set(intervals) == {"tag_points", "alarm_events", "mode_events"}
    assert {str(v) for v in intervals.values()} == {"1 day, 0:00:00"}


async def test_app_branch_alone_works_on_plain_postgres(plain_owner_url, as_role):
    """The app branch alone on a plain Postgres server: no TimescaleDB, no twin schema."""
    owner = as_role(plain_owner_url)
    async with owner.connect() as conn:
        extensions = {r[0] for r in await conn.execute(text("SELECT extname FROM pg_extension"))}
        twin_schema = (
            await conn.execute(text("SELECT 1 FROM pg_namespace WHERE nspname = 'twin'"))
        ).first()
    assert "timescaledb" not in extensions
    assert twin_schema is None
    assert APP_TABLES <= await tables_in(owner, "public")
    assert not (TWIN_TABLES & await tables_in(owner, "public"))
    assert await versions_in(owner) == {"0007"}


async def test_app_schema_keeps_its_foreign_keys_and_partial_indexes(database, as_role):
    owner = as_role(database.owner_url)
    async with owner.connect() as conn:
        fks = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM information_schema.table_constraints "
                    "WHERE table_schema = 'public' AND constraint_type = 'FOREIGN KEY'"
                )
            )
        ).scalar()
        partial = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public' "
                    "AND indexname LIKE 'agent_tasks_one_active_%' AND indexdef LIKE '% WHERE %'"
                )
            )
        ).scalar()
    assert fks == 22
    assert partial == 2


async def test_blyzk_api_writes_both_schemas(database, as_role):
    engine = as_role(database.api_url)
    async with engine.begin() as conn:
        await conn.execute(INSERT_POINT, {"time": datetime.now(UTC)})
        await conn.execute(INSERT_USER)
        await conn.execute(text("DELETE FROM twin.tag_points WHERE tag = 'schema_test'"))
        await conn.execute(text("DELETE FROM public.users WHERE id = 'schema-test'"))


@pytest.mark.parametrize("schema", ["twin", "public"])
async def test_blyzk_api_cannot_change_the_schema(database, as_role, schema):
    engine = as_role(database.api_url)
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text(f"CREATE TABLE {schema}.nope (id int)"))


@pytest.mark.parametrize(
    "statement",
    ["UPDATE public.alembic_version SET version_num = '0'", "SELECT * FROM public.alembic_version"],
)
async def test_blyzk_api_cannot_touch_the_migration_state(database, as_role, statement):
    engine = as_role(database.api_url)
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text(statement))


async def test_retired_logins_do_not_exist(database, as_role):
    owner = as_role(database.owner_url)
    async with owner.connect() as conn:
        rows = await conn.execute(
            text("SELECT rolname FROM pg_roles WHERE rolname IN ('twin_app', 'blyzk_app')")
        )
        assert rows.all() == []
