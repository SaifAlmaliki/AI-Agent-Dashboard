"""drop the CloudHike columns: agent_tasks.job_run_id, widgets and agent_schedules .job_schedule_ids

Revision ID: 0007
Revises: 0006

Nothing reads or writes them any more: rca-jobs queues and dispatches every run and finds what is
due. The downgrade puts the columns back as 0002 made them (their contents are not restored).
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE agent_tasks DROP COLUMN job_run_id")
    op.execute("ALTER TABLE widgets DROP COLUMN job_schedule_ids")
    op.execute("ALTER TABLE agent_schedules DROP COLUMN job_schedule_ids")


def downgrade() -> None:
    op.execute("ALTER TABLE agent_schedules ADD COLUMN job_schedule_ids text[] DEFAULT '{}' NOT NULL")
    op.execute("ALTER TABLE widgets ADD COLUMN job_schedule_ids text[] DEFAULT '{}' NOT NULL")
    op.execute("ALTER TABLE agent_tasks ADD COLUMN job_run_id text")
