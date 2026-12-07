"""time-series tables on TimescaleDB hypertables

Revision ID: 0001
Revises:
"""

import os

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

HYPERTABLES = ("tag_points", "alarm_events", "mode_events")


def upgrade() -> None:
    retention_days = int(os.environ.get("RETENTION_DAYS", "14"))

    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")

    op.execute(
        """
        CREATE TABLE tag_points (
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
        """
        CREATE TABLE alarm_events (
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
        """
        CREATE TABLE mode_events (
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
        """
        CREATE TABLE tag_names (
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
        op.execute(f"SELECT create_hypertable('{table}', by_range('time'))")

    # The unique indexes make ingest idempotent (INSERT ... ON CONFLICT DO NOTHING).
    op.execute("CREATE UNIQUE INDEX tag_points_key ON tag_points (asset_path, tag, time DESC)")
    op.execute(
        "CREATE UNIQUE INDEX alarm_events_key ON alarm_events (event_id, alert_number, state, time)"
    )
    op.execute("CREATE INDEX alarm_events_stacker_time ON alarm_events (stacker, time DESC)")
    op.execute("CREATE UNIQUE INDEX mode_events_key ON mode_events (asset_path, time, mode, state)")
    op.execute("CREATE INDEX mode_events_stacker_time ON mode_events (stacker, time DESC)")

    for table in HYPERTABLES:
        op.execute(
            f"SELECT add_retention_policy('{table}', INTERVAL '{retention_days} days', "
            "if_not_exists => true)"
        )


def downgrade() -> None:
    for table in HYPERTABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("DROP TABLE IF EXISTS tag_names")
