"""1-day chunks for the time-series hypertables

Revision ID: 0003
Revises: 0001

Extends branch "twin". 0001 created the hypertables with TimescaleDB's default 7-day chunks, which
is too coarse for a 14-day retention: retention only drops whole chunks, so up to a week of expired
data stays around. 0001 stays as it was (databases that already ran it keep working); this
revision sets the interval for every database. It only affects chunks created from now on; chunks
that exist keep their size and age out with the retention policy.
"""

from alembic import op

revision = "0003"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = "twin"
HYPERTABLES = ("tag_points", "alarm_events", "mode_events")


def upgrade() -> None:
    for table in HYPERTABLES:
        op.execute(f"SELECT set_chunk_time_interval('{SCHEMA}.{table}', INTERVAL '1 day')")


def downgrade() -> None:
    for table in HYPERTABLES:
        op.execute(f"SELECT set_chunk_time_interval('{SCHEMA}.{table}', INTERVAL '7 days')")
