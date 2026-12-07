import asyncio
import os

from alembic import context
from sqlalchemy.engine import Connection

from rca.core.db import create_engine

# The version table lives in "public", next to the app tables; the plant tables are in "twin".
VERSION_TABLE_SCHEMA = "public"


def _database_url() -> str:
    # Migrations run as the owner role (MIGRATION_DATABASE_URL). RCA_DATABASE_URL is the fallback
    # for local development against a database you own.
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("RCA_DATABASE_URL")
    if not url:
        raise RuntimeError("Set MIGRATION_DATABASE_URL (the blyzk_owner login) to run migrations.")
    return url


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=None, version_table_schema=VERSION_TABLE_SCHEMA
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    engine = create_engine(_database_url())
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=None,
        literal_binds=True,
        version_table_schema=VERSION_TABLE_SCHEMA,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(_run_online())
