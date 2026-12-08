"""roles: operator, engineer, admin (member becomes operator)

Revision ID: 0006
Revises: 0005

The retired `member` role turns into `operator` first, then `users.role` gets its new default and
a CHECK. The data change is not reversed by the downgrade: the old role cannot be told apart.
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'operator' WHERE role = 'member'")
    op.execute("ALTER TABLE users ALTER COLUMN role SET DEFAULT 'operator'")
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT users_role_check "
        "CHECK (role IN ('operator', 'engineer', 'admin'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT users_role_check")
    op.execute("ALTER TABLE users ALTER COLUMN role SET DEFAULT 'member'")
