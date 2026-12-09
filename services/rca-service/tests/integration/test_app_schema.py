import asyncio
import re
import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DefaultClause,
    MetaData,
    Text,
    insert,
    text,
)
from sqlalchemy.exc import IntegrityError
from tests.integration.conftest import downgrade, upgrade
from tests.integration.test_schemas import versions_in

from rca.core.db import create_engine
from rca.db import app_tables
from rca.db.app_tables import agent_approvals, agents, metadata, users

pytestmark = pytest.mark.integration

UUID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NEW_INDEXES = {
    "agent_tasks_status_dispatched_at_idx",
    "agent_tasks_user_source_created_idx",
    "widgets_user_id_idx",
}


@pytest.fixture
async def owner(database):
    engine = create_engine(database.owner_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def txn(owner):
    """The owner connection in a transaction that is rolled back, so tests leave no rows."""
    async with owner.connect() as conn:
        transaction = await conn.begin()
        yield conn
        await transaction.rollback()


def _ignore_migration_state(obj, name, type_, reflected, compare_to) -> bool:
    return not (type_ == "table" and name == "alembic_version")


def _differences(target):
    def compare(sync_conn):
        context = MigrationContext.configure(
            sync_conn,
            opts={
                "compare_type": True,
                "compare_server_default": True,
                "include_object": _ignore_migration_state,
            },
        )
        return compare_metadata(context, target)

    return compare


async def test_app_tables_match_the_migrated_schema(owner):
    async with owner.connect() as conn:
        assert await conn.run_sync(_differences(metadata)) == []


async def test_the_schema_check_reports_differences(owner):
    changed = MetaData()
    for table in metadata.tables.values():
        table.to_metadata(changed)
    changed.tables["agents"].append_column(Column("not_in_the_database", Text))
    changed.tables["widgets"].c.size.server_default = DefaultClause("large")
    changed.tables["agent_tasks"].c.dispatch_attempts.type = BigInteger()
    async with owner.connect() as conn:
        found = await conn.run_sync(_differences(changed))
    kinds = sorted(diff[0] if isinstance(diff, tuple) else diff[0][0] for diff in found)
    assert kinds == ["add_column", "modify_default", "modify_type"]


def predicate_shape(sql: str) -> tuple[str, frozenset[str], str]:
    """(column tested with IN, its values, column tested for NOT NULL) of a partial-index
    predicate, whether written as `status in ('a', 'b')` or as Postgres prints it:
    `(status = ANY (ARRAY['a'::text, 'b'::text]))`."""
    bare = re.sub(r"\b\w+\.(?=\w|\")", "", sql).replace('"', "")
    in_column = re.search(r"(\w+)\s+(?:=\s+ANY|in)\b", bare, re.IGNORECASE)
    not_null = re.search(r"(\w+)\s+is\s+not\s+null", bare, re.IGNORECASE)
    assert in_column and not_null, f"unexpected predicate: {sql}"
    return in_column.group(1), frozenset(re.findall(r"'([^']*)'", bare)), not_null.group(1)


def test_predicate_shape_reads_both_spellings_and_sees_a_changed_value():
    written = "status in ('queued', 'running') and widget_id is not null"
    printed = (
        "((status = ANY (ARRAY['running'::text, 'queued'::text])) AND (widget_id IS NOT NULL))"
    )
    qualified = (
        """agent_tasks."status" in ('queued', 'running') and agent_tasks."widget_id" is not null"""
    )
    assert predicate_shape(written) == predicate_shape(printed) == predicate_shape(qualified)
    assert predicate_shape(written) != predicate_shape(written.replace("'running'", "'failed'"))
    assert predicate_shape(written) != predicate_shape(written.replace("widget_id", "schedule_id"))


async def test_partial_index_predicates_match_the_migrated_schema(owner):
    """Alembic's index comparison ignores `postgresql_where`, so compare the predicates here."""
    declared = {
        index.name: predicate_shape(str(index.dialect_options["postgresql"]["where"]))
        for table in metadata.tables.values()
        for index in table.indexes
        if index.dialect_options["postgresql"]["where"] is not None
    }
    async with owner.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT c.relname, pg_get_expr(i.indpred, i.indrelid) FROM pg_index i "
                "JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE i.indpred IS NOT NULL AND c.relnamespace = 'public'::regnamespace"
            )
        )
        migrated = {name: predicate_shape(predicate) for name, predicate in rows}
    assert set(declared) == {
        "agent_tasks_one_active_widget_update",
        "agent_tasks_one_active_schedule_run",
    }
    assert migrated == declared


# every (table, column) 0005 puts a CHECK on
CHECKED_COLUMNS = [
    ("widgets", "status"),
    ("widgets", "size"),
    ("agent_schedules", "status"),
    ("agent_tasks", "status"),
    ("agent_tasks", "source"),
    ("ai_usage", "source"),
    ("ai_usage", "kind"),
    ("agent_approvals", "decision"),
    ("agent_browsers", "session_kind"),
    ("agent_messages", "role"),
    ("users", "role"),
]


async def _seed_owner(conn) -> tuple[str, uuid.UUID]:
    user_id = (
        await conn.execute(
            insert(users)
            .values(name="Schema Test", email=f"{uuid.uuid4()}@example.com", password_hash="x")
            .returning(users.c.id)
        )
    ).scalar_one()
    agent_id = (
        await conn.execute(
            insert(agents)
            .values(user_id=user_id, name="a", avatar="a", color="c")
            .returning(agents.c.id)
        )
    ).scalar_one()
    return user_id, agent_id


def _minimal_row(table: str, user_id: str, agent_id: uuid.UUID) -> dict:
    owner = {"user_id": user_id}
    both = {**owner, "agent_id": agent_id}
    usage = {"run_id": uuid.uuid4(), "source": "chat", "kind": "agent", "model": "m"}
    return {
        "users": {"name": "n", "email": f"{uuid.uuid4()}@example.com", "password_hash": "x"},
        "widgets": {**both, "title": "t", "data": {}},
        "agent_schedules": {**both, "title": "t", "brief": "b", "rule": {}},
        "agent_tasks": {**both, "title": "t", "prompt": "p"},
        "ai_usage": {**owner, **usage},
        "agent_approvals": {**both, "id": uuid.uuid4(), "decision": "approved"},
        "agent_browsers": {**both, "context_id": "c"},
        "agent_messages": {**both, "role": "user"},
    }[table]


@pytest.mark.parametrize(("table", "column"), CHECKED_COLUMNS)
async def test_text_enums_are_checked(txn, table, column):
    user_id, agent_id = await _seed_owner(txn)
    row = {**_minimal_row(table, user_id, agent_id), column: "nope"}
    with pytest.raises(IntegrityError, match=f"{table}_{column}_check"):
        await txn.execute(insert(app_tables.metadata.tables[table]).values(row))


async def test_a_browser_without_a_session_kind_is_allowed(txn):
    user_id, agent_id = await _seed_owner(txn)
    row = _minimal_row("agent_browsers", user_id, agent_id)
    await txn.execute(insert(app_tables.agent_browsers).values({**row, "session_kind": None}))


async def test_check_constraints_list_the_same_values_as_the_tables(owner):
    expected = {
        constraint.name: set(re.findall(r"'([^']*)'", str(constraint.sqltext)))
        for table in metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert {name.rsplit("_check", 1)[0] for name in expected} == {
        f"{t}_{c}" for t, c in CHECKED_COLUMNS
    }
    async with owner.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE contype = 'c' AND connamespace = 'public'::regnamespace"
            )
        )
        actual = {name: set(re.findall(r"'([^']*)'", definition)) for name, definition in rows}
    assert actual == expected


async def test_users_id_defaults_to_a_uuid(txn):
    user_id = (
        await txn.execute(
            insert(users)
            .values(name="Default Id", email="default-id@example.com", password_hash="x")
            .returning(users.c.id)
        )
    ).scalar_one()
    assert UUID_PATTERN.match(user_id)


async def test_new_indexes_exist(owner):
    async with owner.connect() as conn:
        rows = await conn.execute(
            text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
        )
        assert NEW_INDEXES <= {r[0] for r in rows}


async def test_an_approval_id_is_chosen_by_the_caller(txn):
    user_id, agent_id = await _seed_owner(txn)
    card_id = uuid.uuid4()
    await txn.execute(
        insert(agent_approvals).values(
            id=card_id, agent_id=agent_id, user_id=user_id, decision="declined"
        )
    )
    with pytest.raises(IntegrityError, match="agent_approvals_pkey"):
        await txn.execute(
            insert(agent_approvals).values(
                id=card_id, agent_id=agent_id, user_id=user_id, decision="approved"
            )
        )


async def test_0005_downgrades_and_upgrades_again(plain_owner_url):
    """On the plain database: 0005 leaves no trace after a downgrade and applies again."""
    owner = create_engine(plain_owner_url)
    try:
        await asyncio.to_thread(downgrade, plain_owner_url, "0002")
        assert await versions_in(owner) == {"0002"}
        async with owner.connect() as conn:
            left = await conn.execute(
                text(
                    "SELECT (SELECT count(*) FROM pg_constraint WHERE conname LIKE '%\\_check' "
                    "AND connamespace = 'public'::regnamespace), "
                    "(SELECT count(*) FROM pg_indexes WHERE indexname = ANY(:names)), "
                    "(SELECT count(*) FROM information_schema.columns WHERE table_name = "
                    "'agent_tasks' AND column_name IN ('dispatched_at', 'dispatch_attempts'))"
                ),
                {"names": sorted(NEW_INDEXES)},
            )
            assert left.one() == (0, 0, 0)
    finally:
        await asyncio.to_thread(upgrade, plain_owner_url, "app@head")
        assert await versions_in(owner) == {"0007"}
        await owner.dispose()


async def test_0006_turns_member_rows_into_operators(plain_owner_url):
    """On the plain database: a `member` user from before 0006 becomes an `operator`, then the
    CHECK and the new default apply; the downgrade takes both away again."""
    owner = create_engine(plain_owner_url)
    try:
        await asyncio.to_thread(downgrade, plain_owner_url, "0005")
        assert await versions_in(owner) == {"0005"}
        async with owner.begin() as conn:
            await conn.execute(text("DELETE FROM users WHERE email LIKE 'm0006-%'"))
            await conn.execute(
                text(
                    "INSERT INTO users (name, email, password_hash, role) VALUES "
                    "('Old Member', 'm0006-member@example.com', 'x', 'member'), "
                    "('Old Admin', 'm0006-admin@example.com', 'x', 'admin')"
                )
            )
        await asyncio.to_thread(upgrade, plain_owner_url, "app@head")
        async with owner.begin() as conn:
            roles = dict(
                (
                    await conn.execute(
                        text("SELECT name, role FROM users WHERE email LIKE 'm0006-%'")
                    )
                ).all()
            )
            assert roles == {"Old Member": "operator", "Old Admin": "admin"}
            default = (
                await conn.execute(
                    text(
                        "SELECT column_default FROM information_schema.columns "
                        "WHERE table_name = 'users' AND column_name = 'role'"
                    )
                )
            ).scalar()
            assert default.startswith("'operator'")
            with pytest.raises(IntegrityError, match="users_role_check"):
                async with conn.begin_nested():
                    await conn.execute(text("UPDATE users SET role = 'member'"))
            await conn.execute(text("DELETE FROM users WHERE email LIKE 'm0006-%'"))
    finally:
        await asyncio.to_thread(upgrade, plain_owner_url, "app@head")
        assert await versions_in(owner) == {"0007"}
        await owner.dispose()


CLOUDHIKE_COLUMNS = (
    ("agent_tasks", "job_run_id"),
    ("widgets", "job_schedule_ids"),
    ("agent_schedules", "job_schedule_ids"),
)


async def cloudhike_columns_left(engine) -> set[tuple[str, str]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND column_name IN ('job_run_id', 'job_schedule_ids')"
            )
        )
        return {(table, column) for table, column in rows}


async def test_cloudhike_columns_are_gone(owner):
    assert await cloudhike_columns_left(owner) == set()
    for table, column in CLOUDHIKE_COLUMNS:
        assert column not in app_tables.metadata.tables[table].c


async def test_0007_downgrades_with_the_old_defaults_and_upgrades_again(plain_owner_url):
    """On the plain database: going back to 0006 puts the three columns back as 0002 had them
    (the text lists empty and not null), and going forward drops them again."""
    owner = create_engine(plain_owner_url)
    try:
        await asyncio.to_thread(downgrade, plain_owner_url, "0006")
        assert await versions_in(owner) == {"0006"}
        assert await cloudhike_columns_left(owner) == set(CLOUDHIKE_COLUMNS)
        async with owner.connect() as conn:
            columns = {
                (r[0], r[1]): (r[2], r[3])
                for r in await conn.execute(
                    text(
                        "SELECT table_name, column_name, is_nullable, column_default "
                        "FROM information_schema.columns WHERE column_name IN "
                        "('job_run_id', 'job_schedule_ids') AND table_schema = 'public'"
                    )
                )
            }
        assert columns[("agent_tasks", "job_run_id")] == ("YES", None)
        for table in ("widgets", "agent_schedules"):
            nullable, default = columns[(table, "job_schedule_ids")]
            assert nullable == "NO" and default.startswith("'{}'")
    finally:
        await asyncio.to_thread(upgrade, plain_owner_url, "app@head")
        assert await versions_in(owner) == {"0007"}
        assert await cloudhike_columns_left(owner) == set()
        await owner.dispose()
