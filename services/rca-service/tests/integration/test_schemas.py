from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from rca.core.db import create_engine

pytestmark = pytest.mark.integration

TWIN_TABLES = {"tag_points", "alarm_events", "mode_events", "tag_names"}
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


async def test_app_schema_has_the_drizzle_export_constraints(database, as_role):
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


async def test_twin_app_writes_twin_and_is_shut_out_of_public(database, as_role):
    engine = as_role(database.twin_url)
    async with engine.begin() as conn:
        await conn.execute(INSERT_POINT, {"time": datetime.now(UTC)})
        await conn.execute(text("DELETE FROM twin.tag_points WHERE tag = 'schema_test'"))
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("SELECT 1 FROM public.users"))
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("CREATE TABLE twin.nope (id int)"))


async def test_blyzk_app_writes_public_and_is_shut_out_of_twin(database, as_role):
    engine = as_role(database.blyzk_url)
    async with engine.begin() as conn:
        await conn.execute(INSERT_USER)
        await conn.execute(text("DELETE FROM public.users WHERE id = 'schema-test'"))
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("SELECT 1 FROM twin.tag_points"))
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("CREATE TABLE public.nope (id int)"))


@pytest.mark.parametrize("role_url", ["twin_url", "blyzk_url"])
async def test_app_roles_cannot_touch_the_migration_state(database, as_role, role_url):
    engine = as_role(getattr(database, role_url))
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("UPDATE public.alembic_version SET version_num = '0'"))
