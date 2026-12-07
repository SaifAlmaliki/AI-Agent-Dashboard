"""stops, incidents and anomalies; retention moves out of TimescaleDB

Revision ID: 0004
Revises: 0003

Extends branch "twin". The derived tables are written by rca-detect (as twin_app, through the
default privileges from infra/db/grants.sql).

The TimescaleDB retention policies of 0001 go: they judge age by the wall clock, which would drop
replayed data (dated weeks ago) as soon as it arrives. rca-detect runs retention itself on the
source clock. `drop_chunks` needs the table owner and rca-detect is twin_app, so
twin.drop_raw_chunks() runs it as the owner (SECURITY DEFINER) and is the only thing twin_app may
call for that.
"""

import os

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = "twin"
HYPERTABLES = ("tag_points", "alarm_events", "mode_events")


def upgrade() -> None:
    for table in HYPERTABLES:
        op.execute(f"SELECT remove_retention_policy('{SCHEMA}.{table}', if_exists => true)")

    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.stops (
            id uuid PRIMARY KEY,
            stacker integer NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz,
            duration_s double precision,
            packml_state integer,
            packml_mode integer,
            manual boolean NOT NULL DEFAULT false,
            first_alarm text,
            alarm_count integer NOT NULL DEFAULT 0,
            short boolean NOT NULL DEFAULT false,
            data_gap boolean NOT NULL DEFAULT false,
            source text NOT NULL,
            incident_id uuid,
            UNIQUE (stacker, started_at)
        )
        """
    )
    op.execute(f"CREATE INDEX stops_stacker_started ON {SCHEMA}.stops (stacker, started_at DESC)")
    op.execute(f"CREATE INDEX stops_incident ON {SCHEMA}.stops (incident_id)")

    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.incidents (
            id uuid PRIMARY KEY,
            stacker integer NOT NULL,
            title text NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz,
            downtime_s double precision NOT NULL,
            stop_count integer NOT NULL,
            manual boolean NOT NULL,
            status text NOT NULL CHECK (status IN ('open', 'resolved', 'dismissed')),
            dismissed_by text,
            dismissed_by_sub text,
            dismissed_at timestamptz,
            dismiss_reason text,
            source text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        f"CREATE INDEX incidents_stacker_started ON {SCHEMA}.incidents (stacker, started_at DESC)"
    )

    op.execute(
        f"""
        CREATE TABLE {SCHEMA}.anomalies (
            id uuid PRIMARY KEY,
            stacker integer NOT NULL,
            asset_path text NOT NULL,
            tag text NOT NULL,
            detector text NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz,
            peak double precision NOT NULL,
            score double precision NOT NULL,
            direction text NOT NULL,
            source text NOT NULL,
            UNIQUE (stacker, tag, detector, started_at)
        )
        """
    )
    op.execute(
        f"CREATE INDEX anomalies_stacker_started ON {SCHEMA}.anomalies (stacker, started_at DESC)"
    )

    drops = "\n".join(
        f"            PERFORM drop_chunks('{SCHEMA}.{table}', older_than => older_than);"
        for table in HYPERTABLES
    )
    op.execute(
        f"""
        CREATE FUNCTION {SCHEMA}.drop_raw_chunks(older_than timestamptz) RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF older_than > now() THEN
                RAISE EXCEPTION 'drop_raw_chunks: cutoff % is in the future', older_than;
            END IF;
{drops}
        END
        $$
        """
    )
    op.execute(f"REVOKE ALL ON FUNCTION {SCHEMA}.drop_raw_chunks(timestamptz) FROM PUBLIC")
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'twin_app') THEN
                GRANT EXECUTE ON FUNCTION {SCHEMA}.drop_raw_chunks(timestamptz) TO twin_app;
            ELSE
                RAISE NOTICE 'role twin_app missing: {SCHEMA}.drop_raw_chunks not granted';
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    retention_days = int(os.environ.get("RETENTION_DAYS", "30"))

    op.execute(f"DROP FUNCTION IF EXISTS {SCHEMA}.drop_raw_chunks(timestamptz)")
    for table in ("anomalies", "incidents", "stops"):
        op.execute(f"DROP TABLE IF EXISTS {SCHEMA}.{table}")
    for table in HYPERTABLES:
        op.execute(
            f"SELECT add_retention_policy('{SCHEMA}.{table}', INTERVAL '{retention_days} days', "
            "if_not_exists => true)"
        )
