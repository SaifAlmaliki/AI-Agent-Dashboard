import asyncio
import os

from alembic import context
from sqlalchemy import text
from sqlalchemy.engine import Connection

from rca.core.db import create_engine

# The version table lives in "public", next to the app tables; the plant tables are in "twin".
VERSION_TABLE_SCHEMA = "public"
# The one login every backend program uses (infra/db/grants.sql gives it the table privileges).
RUNTIME_ROLE = "blyzk_api"


def _database_url() -> str:
    # Migrations run as the owner role (MIGRATION_DATABASE_URL). RCA_DATABASE_URL is the fallback
    # for local development against a database you own.
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("RCA_DATABASE_URL")
    if not url:
        raise RuntimeError("Set MIGRATION_DATABASE_URL (the blyzk_owner login) to run migrations.")
    return url


def _runtime_role_grants(connection: Connection) -> None:
    """What the default privileges cannot say, re-applied after every upgrade.

    The migration state stays closed to the runtime login, and it may call the one SECURITY DEFINER
    function that drops old raw chunks (revision 0004 grants it only to the retired twin_app).
    """
    connection.execute(
        text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{RUNTIME_ROLE}') THEN
                    REVOKE ALL ON TABLE {VERSION_TABLE_SCHEMA}.alembic_version FROM {RUNTIME_ROLE};
                    IF to_regprocedure('twin.drop_raw_chunks(timestamptz)') IS NOT NULL THEN
                        GRANT EXECUTE ON FUNCTION twin.drop_raw_chunks(timestamptz)
                            TO {RUNTIME_ROLE};
                    END IF;
                END IF;
            END
            $$
            """
        )
    )


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=None, version_table_schema=VERSION_TABLE_SCHEMA
    )
    with context.begin_transaction():
        context.run_migrations()
        _runtime_role_grants(connection)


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
