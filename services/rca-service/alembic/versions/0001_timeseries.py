"""time-series tables on TimescaleDB hypertables, in schema twin

Revision ID: 0001
Revises:

Branch "twin": independent of branch "app" (0002), so plain Postgres can run the app tables alone.
`alembic upgrade heads` runs both; `alembic upgrade twin@head` only this one.
"""

import os

from alembic import op

revision = "0001"
down_revision = None
branch_labels = ("twin",)
depends_on = None

SCHEMA = "twin"
HYPERTABLES = ("tag_points", "alarm_events", "mode_events")


def upgrade() -> None:
    retention_days = int(os.environ.get("RETENTION_DAYS", "30"))

    # infra/db/grants.sql normally creates the schema and the extension (superuser) and grants
    # twin_app its default privileges; both statements are no-ops there.
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")

    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.tag_points (
            time timestamptz NOT NULL,
            asset_path text NOT NULL,
            tag text NOT NULL,
            value_num double precision,
            value_text text,
            quality text NOT NULL,
            source text NOT NULL,
            raw_key text NOT NULL,
            clock_skew boolean NOT NULL DEFAULT false
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.alarm_events (
            time timestamptz NOT NULL,
            asset_path text NOT NULL,
            stacker integer NOT NULL,
            station text NOT NULL,
            alert_number integer NOT NULL,
            alert_type text NOT NULL,
            text text NOT NULL,
            state text NOT NULL,
            event_id text NOT NULL,
            source text NOT NULL
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.mode_events (
            time timestamptz NOT NULL,
            asset_path text NOT NULL,
            stacker integer NOT NULL,
            mode text NOT NULL,
            state text NOT NULL,
            source text NOT NULL
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.tag_names (
            asset_path text NOT NULL,
            tag text NOT NULL,
            name text,
            unit text,
            last_value_num double precision,
            last_value_text text,
            last_ts timestamptz,
            PRIMARY KEY (asset_path, tag)
        )
        """
    )

    for table in HYPERTABLES:
        op.execute(f"SELECT create_hypertable('{SCHEMA}.{table}', by_range('time'))")

    # The unique indexes make ingest idempotent (INSERT ... ON CONFLICT DO NOTHING).
    op.execute(
        f"CREATE UNIQUE INDEX tag_points_key ON {SCHEMA}.tag_points (asset_path, tag, time DESC)"
    )
    op.execute(
        "CREATE UNIQUE INDEX alarm_events_key "
        f"ON {SCHEMA}.alarm_events (event_id, alert_number, state, time)"
    )
    op.execute(
        f"CREATE INDEX alarm_events_stacker_time ON {SCHEMA}.alarm_events (stacker, time DESC)"
    )
    op.execute(
        "CREATE UNIQUE INDEX mode_events_key "
        f"ON {SCHEMA}.mode_events (asset_path, time, mode, state)"
    )
    op.execute(
        f"CREATE INDEX mode_events_stacker_time ON {SCHEMA}.mode_events (stacker, time DESC)"
    )

    for table in HYPERTABLES:
        op.execute(
            f"SELECT add_retention_policy('{SCHEMA}.{table}', INTERVAL '{retention_days} days', "
            "if_not_exists => true)"
        )


def downgrade() -> None:
    for table in HYPERTABLES:
        op.execute(f"DROP TABLE IF EXISTS {SCHEMA}.{table}")
    op.execute(f"DROP TABLE IF EXISTS {SCHEMA}.tag_names")
