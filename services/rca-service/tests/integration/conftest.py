import asyncio
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import asyncpg
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import insert, text
from sqlalchemy.engine import URL, make_url

from rca.api.app import create_app
from rca.core.db import create_engine
from rca.core.security import hash_password
from rca.core.settings import Settings
from rca.db.app_tables import metadata, users

SERVICE_ROOT = Path(__file__).resolve().parents[2]
INFRA_DB = SERVICE_ROOT.parents[1] / "infra" / "db"
DB_NAME = "blyzk_test"
PLAIN_DB_NAME = "blyzk_test_plain"
TWIN_TABLES = (
    "twin.tag_points",
    "twin.alarm_events",
    "twin.mode_events",
    "twin.tag_names",
    "twin.stops",
    "twin.incidents",
    "twin.anomalies",
)
PASSWORDS = {"blyzk_owner": "test-owner", "blyzk_api": "test-blyzk-api"}


@dataclass(frozen=True)
class TestDatabase:
    __test__ = False  # not a test class, despite the name

    owner_url: str
    api_url: str


def _asyncpg_dsn(url: URL) -> str:
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def _role_url(admin: URL, role: str, database: str = DB_NAME) -> str:
    return admin.set(
        drivername="postgresql+asyncpg", username=role, password=PASSWORDS[role], database=database
    ).render_as_string(hide_password=False)


async def _create_plain_database(admin: URL) -> None:
    """An empty database owned by blyzk_owner: no grants.sql, so no timescaledb, vector or twin."""
    conn = await asyncpg.connect(_asyncpg_dsn(admin.set(database="postgres")))
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{PLAIN_DB_NAME}" WITH (FORCE)')
        await conn.execute(
            f'CREATE DATABASE "{PLAIN_DB_NAME}" OWNER blyzk_owner TEMPLATE template0'
        )
    finally:
        await conn.close()


async def _provision(admin: URL) -> None:
    """Does what infra/db/10-init.sh does, with the same SQL files, on a fresh database."""
    conn = await asyncpg.connect(_asyncpg_dsn(admin.set(database="postgres")))
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{DB_NAME}" WITH (FORCE)')
        for setting, role in (
            ("blyzk.owner_password", "blyzk_owner"),
            ("blyzk.api_password", "blyzk_api"),
        ):
            await conn.fetch("SELECT set_config($1, $2, false)", setting, PASSWORDS[role])
        await conn.execute((INFRA_DB / "roles.sql").read_text(encoding="utf-8"))
        await conn.execute(f'CREATE DATABASE "{DB_NAME}" OWNER blyzk_owner')
    finally:
        await conn.close()
    conn = await asyncpg.connect(_asyncpg_dsn(admin.set(database=DB_NAME)))
    try:
        await conn.execute((INFRA_DB / "grants.sql").read_text(encoding="utf-8"))
    finally:
        await conn.close()


def _alembic(run, owner_url: str, target: str) -> None:
    previous = os.environ.get("MIGRATION_DATABASE_URL")
    os.environ["MIGRATION_DATABASE_URL"] = owner_url
    try:
        run(Config(str(SERVICE_ROOT / "alembic.ini")), target)
    finally:
        if previous is None:
            os.environ.pop("MIGRATION_DATABASE_URL")
        else:
            os.environ["MIGRATION_DATABASE_URL"] = previous


def upgrade(owner_url: str, target: str) -> None:
    """`alembic upgrade <target>` as blyzk_owner."""
    _alembic(command.upgrade, owner_url, target)


def downgrade(owner_url: str, target: str) -> None:
    """`alembic downgrade <target>` as blyzk_owner."""
    _alembic(command.downgrade, owner_url, target)


@pytest.fixture(scope="session")
def database() -> TestDatabase:
    """A fresh `blyzk_test` database with the production roles, migrated to head by blyzk_owner.

    RCA_TEST_DATABASE_URL is a superuser URL of a TimescaleDB server; its database name is ignored.
    """
    raw = os.environ.get("RCA_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("RCA_TEST_DATABASE_URL is not set; point it at a TimescaleDB (superuser)")
    admin = make_url(raw)
    asyncio.run(_provision(admin))
    owner_url = _role_url(admin, "blyzk_owner")
    upgrade(owner_url, "heads")
    return TestDatabase(owner_url=owner_url, api_url=_role_url(admin, "blyzk_api"))


@pytest.fixture(scope="session")
def plain_owner_url(database: TestDatabase) -> str:
    """Owner URL of a plain Postgres database (no TimescaleDB), migrated with `app@head` only."""
    admin = make_url(os.environ["RCA_TEST_DATABASE_URL"])
    asyncio.run(_create_plain_database(admin))
    url = _role_url(admin, "blyzk_owner", PLAIN_DB_NAME)
    upgrade(url, "app@head")
    return url


@pytest.fixture(scope="session")
def migrated_url(database: TestDatabase) -> str:
    """The one backend login (blyzk_api), on the migrated database."""
    return database.api_url


@pytest.fixture
async def engine(database: TestDatabase):
    """An engine for blyzk_api on emptied raw and derived tables (only the owner may TRUNCATE)."""
    owner = create_engine(database.owner_url)
    async with owner.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TWIN_TABLES)}"))
    await owner.dispose()
    engine = create_engine(database.api_url)
    try:
        yield engine
    finally:
        await engine.dispose()


APP_TABLES = ", ".join(f"public.{table.name}" for table in metadata.sorted_tables)


@pytest.fixture
async def api_engine(database: TestDatabase, engine):
    """`engine` with every app table emptied first (only the owner may TRUNCATE)."""
    owner = create_engine(database.owner_url)
    async with owner.begin() as conn:
        await conn.execute(text(f"TRUNCATE {APP_TABLES} CASCADE"))
    await owner.dispose()
    return engine


@pytest.fixture
def api_app(database: TestDatabase, api_engine):
    settings = Settings(
        _env_file=None,
        RCA_DATABASE_URL=database.api_url,
        RCA_SHARED_SECRET="x" * 32,
        TWIN_ENABLED=False,
        TEMPLATE_PATH=str(SERVICE_ROOT / "config" / "stacker.yaml"),
    )
    return create_app(settings, engine=api_engine)


@pytest.fixture
async def api_client(api_app):
    transport = httpx.ASGITransport(app=api_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def make_user(api_engine):
    """`await make_user(role=..., ...)` inserts a user and returns its fields plus the password."""

    async def make(
        *,
        role: str = "operator",
        email: str | None = None,
        password: str = "correct horse",
        must_change_password: bool = False,
        disabled: bool = False,
    ) -> dict:
        user = {
            "id": str(uuid.uuid4()),
            "name": f"Test {role}",
            "email": email or f"{role}-{uuid.uuid4().hex[:8]}@example.com",
            "role": role,
            "password": password,
            "must_change_password": must_change_password,
        }
        async with api_engine.begin() as conn:
            await conn.execute(
                insert(users).values(
                    id=user["id"],
                    name=user["name"],
                    email=user["email"],
                    password_hash=hash_password(password),
                    role=role,
                    must_change_password=must_change_password,
                    disabled_at=datetime.now(UTC) if disabled else None,
                )
            )
        return user

    return make


@pytest.fixture
def login(api_client):
    """`await login(user)` signs in through the API and returns bearer headers."""

    async def sign_in(user: dict) -> dict[str, str]:
        r = await api_client.post(
            "/v1/auth/sign-in", json={"email": user["email"], "password": user["password"]}
        )
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    return sign_in
