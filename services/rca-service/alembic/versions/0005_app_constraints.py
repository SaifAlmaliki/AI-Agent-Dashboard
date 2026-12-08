"""app constraints: text enums as CHECKs, indexes, task dispatch columns, a default for users.id

Revision ID: 0005
Revises: 0002

Additive only: Drizzle (Next.js) keeps working on the same tables until it is removed. The
`users.role` CHECK comes in 0006 (it needs the data change from member to operator) and the
`agent_tasks.job_run_id` / `job_schedule_ids` columns go in 0007.

The CHECKs fail on a database that holds a value outside the lists below; fix the rows first.
"""

from alembic import op

revision = "0005"
down_revision = "0002"
branch_labels = None
depends_on = None

CHECKS = {
    "widgets": {
        "status": ("proposed", "active", "applied"),
        "size": ("small", "medium", "large"),
    },
    "agent_schedules": {"status": ("proposed", "active", "declined", "finished")},
    "agent_tasks": {
        "status": ("queued", "running", "succeeded", "failed"),
        "source": ("chat", "widget", "schedule"),
    },
    "ai_usage": {
        "source": ("chat", "task", "widget", "schedule"),
        "kind": ("agent", "browser", "web_search"),
    },
    "agent_approvals": {"decision": ("approved", "declined")},
    "agent_browsers": {"session_kind": ("agent", "login")},  # NULL stays allowed
    "agent_messages": {"role": ("user", "agent")},
}

INDEXES = [
    ("agent_tasks_status_dispatched_at_idx", "agent_tasks", "(status, dispatched_at)"),
    ("agent_tasks_user_source_created_idx", "agent_tasks", "(user_id, source, created_at)"),
    ("widgets_user_id_idx", "widgets", "(user_id)"),
]


def upgrade() -> None:
    op.execute("ALTER TABLE users ALTER COLUMN id SET DEFAULT gen_random_uuid()::text")
    op.execute("ALTER TABLE agent_tasks ADD COLUMN dispatched_at timestamp with time zone")
    op.execute("ALTER TABLE agent_tasks ADD COLUMN dispatch_attempts integer DEFAULT 0 NOT NULL")
    for table, columns in CHECKS.items():
        for column, values in columns.items():
            listed = ", ".join(f"'{value}'" for value in values)
            op.execute(
                f'ALTER TABLE "{table}" ADD CONSTRAINT "{table}_{column}_check" '
                f"CHECK ({column} IN ({listed}))"
            )
    for name, table, columns in INDEXES:
        op.execute(f'CREATE INDEX "{name}" ON "{table}" {columns}')


def downgrade() -> None:
    for name, _table, _columns in INDEXES:
        op.execute(f'DROP INDEX "{name}"')
    for table, columns in CHECKS.items():
        for column in columns:
            op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{table}_{column}_check"')
    op.execute("ALTER TABLE agent_tasks DROP COLUMN dispatch_attempts")
    op.execute("ALTER TABLE agent_tasks DROP COLUMN dispatched_at")
    op.execute("ALTER TABLE users ALTER COLUMN id DROP DEFAULT")
