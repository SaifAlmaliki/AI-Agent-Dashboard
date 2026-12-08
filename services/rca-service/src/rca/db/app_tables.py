"""SQLAlchemy Core definitions of the app tables in schema `public`.

The migrations (`alembic/versions/0002_app_schema.py`, `0005_app_constraints.py`,
`0006_roles.py`) are hand-written SQL; `tests/integration/test_app_schema.py` fails when this
module and the migrated database disagree, so edit both together. The text enums below are the
one list of allowed values: schemas and services import them, and the CHECK constraints are built
from them.
"""

from typing import get_args

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from rca.core.permissions import Role

USER_ROLES = get_args(Role)
WIDGET_STATUSES = ("proposed", "active", "applied")
WIDGET_SIZES = ("small", "medium", "large")
SCHEDULE_STATUSES = ("proposed", "active", "declined", "finished")
TASK_STATUSES = ("queued", "running", "succeeded", "failed")
TASK_SOURCES = ("chat", "widget", "schedule")
USAGE_SOURCES = ("chat", "task", "widget", "schedule")
USAGE_KINDS = ("agent", "browser", "web_search")
APPROVAL_DECISIONS = ("approved", "declined")
SESSION_KINDS = ("agent", "login")
MESSAGE_ROLES = ("user", "agent")

metadata = MetaData()

_UUID = UUID(as_uuid=True)
_TIMESTAMP = DateTime(timezone=True)
_NEW_UUID = text("gen_random_uuid()")
_EMPTY_TEXT_ARRAY = text("'{}'")
_EMPTY_JSON_ARRAY = text("'[]'::jsonb")


def _created_at() -> Column:
    return Column("created_at", _TIMESTAMP, nullable=False, server_default=func.now())


def _updated_at() -> Column:
    return Column("updated_at", _TIMESTAMP, nullable=False, server_default=func.now())


def _id() -> Column:
    return Column("id", _UUID, primary_key=True, server_default=_NEW_UUID)


def _text_enum(table: str, column: str, values: tuple[str, ...]) -> CheckConstraint:
    listed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({listed})", name=f"{table}_{column}_check")


def _ref(table: str, column: str, target: str, ondelete: str) -> ForeignKey:
    """A foreign key named the way drizzle-kit named them: `<table>_<column>_<target>_fk`."""
    name = f"{table}_{column}_{target.replace('.', '_')}_fk"
    return ForeignKey(target, ondelete=ondelete, name=name)


def _owner(table: str) -> Column:
    return Column("user_id", Text, _ref(table, "user_id", "users.id", "CASCADE"), nullable=False)


def _agent(table: str, *, primary_key: bool = False) -> Column:
    return Column(
        "agent_id",
        _UUID,
        _ref(table, "agent_id", "agents.id", "CASCADE"),
        primary_key=primary_key,
        nullable=False,
    )


users = Table(
    "users",
    metadata,
    Column("id", Text, primary_key=True, server_default=text("(gen_random_uuid())::text")),
    Column("name", Text, nullable=False),
    Column("email", Text, nullable=False),
    Column("image", Text),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False, server_default="operator"),
    Column("must_change_password", Boolean, nullable=False, server_default=text("true")),
    Column("disabled_at", _TIMESTAMP),
    Column("failed_sign_ins", Integer, nullable=False, server_default=text("0")),
    Column("locked_until", _TIMESTAMP),
    _created_at(),
    _updated_at(),
    Column("last_sign_in_at", _TIMESTAMP),
    UniqueConstraint("email", name="users_email_unique"),
    _text_enum("users", "role", USER_ROLES),
)

sessions = Table(
    "sessions",
    metadata,
    Column("id", Text, primary_key=True),
    _owner("sessions"),
    _created_at(),
    Column("expires_at", _TIMESTAMP, nullable=False),
    Index("sessions_user_id_idx", "user_id"),
)

dashboards = Table(
    "dashboards",
    metadata,
    _id(),
    _owner("dashboards"),
    Column("name", Text, nullable=False),
    Column("icon", Text, nullable=False),
    Column("color", Text, nullable=False),
    Column("template", Text, nullable=False, server_default="blank"),
    Column("appearance", JSONB),
    _created_at(),
    _updated_at(),
    Index("dashboards_user_id_idx", "user_id"),
)

agents = Table(
    "agents",
    metadata,
    _id(),
    _owner("agents"),
    Column("name", Text, nullable=False),
    Column("avatar", Text, nullable=False),
    Column("color", Text, nullable=False),
    Column("instructions", Text),
    _created_at(),
    _updated_at(),
    Index("agents_user_id_idx", "user_id"),
)

agent_browsers = Table(
    "agent_browsers",
    metadata,
    _agent("agent_browsers", primary_key=True),
    _owner("agent_browsers"),
    Column("context_id", Text, nullable=False),
    Column("signed_in_hosts", ARRAY(Text), nullable=False, server_default=_EMPTY_TEXT_ARRAY),
    Column("session_id", Text),
    Column("session_kind", Text),
    Column("live_view_url", Text),
    Column("current_url", Text),
    Column("lease_expires_at", _TIMESTAMP),
    Column("last_session_ended_at", _TIMESTAMP),
    _text_enum("agent_browsers", "session_kind", SESSION_KINDS),
)

widgets = Table(
    "widgets",
    metadata,
    _id(),
    _owner("widgets"),
    _agent("widgets"),
    Column("dashboard_id", _UUID, _ref("widgets", "dashboard_id", "dashboards.id", "CASCADE")),
    Column("status", Text, nullable=False, server_default="proposed"),
    Column("edits_widget_id", _UUID, _ref("widgets", "edits_widget_id", "widgets.id", "CASCADE")),
    Column("edit_fields", ARRAY(Text)),
    Column("title", Text, nullable=False),
    Column("subtitle", Text),
    Column("data", JSONB, nullable=False),
    Column("proposed_designs", JSONB, nullable=False, server_default=_EMPTY_JSON_ARRAY),
    Column("chosen_design", Integer),
    Column("design", JSONB),
    Column("size", Text, nullable=False, server_default="medium"),
    Column("layout", JSONB),
    Column("appearance", JSONB),
    Column("locked", Boolean, nullable=False, server_default=text("false")),
    Column("schedule", JSONB),
    Column("schedule_enabled", Boolean, nullable=False, server_default=text("true")),
    Column("refresh_brief", Text),
    Column("timezone", Text, nullable=False, server_default="UTC"),
    Column("private_brief", Boolean, nullable=False, server_default=text("false")),
    Column("private_data", Boolean, nullable=False, server_default=text("false")),
    Column("job_schedule_ids", ARRAY(Text), nullable=False, server_default=_EMPTY_TEXT_ARRAY),
    Column("data_updated_at", _TIMESTAMP, nullable=False, server_default=func.now()),
    Column("last_run_at", _TIMESTAMP),
    Column("sync_error", Text),
    _created_at(),
    _text_enum("widgets", "status", WIDGET_STATUSES),
    _text_enum("widgets", "size", WIDGET_SIZES),
    Index("widgets_agent_id_idx", "agent_id", "status"),
    Index("widgets_dashboard_id_idx", "dashboard_id", "status"),
    Index("widgets_user_id_idx", "user_id"),
)

agent_schedules = Table(
    "agent_schedules",
    metadata,
    _id(),
    _owner("agent_schedules"),
    _agent("agent_schedules"),
    Column("status", Text, nullable=False, server_default="proposed"),
    Column("enabled", Boolean, nullable=False, server_default=text("true")),
    Column("title", Text, nullable=False),
    Column("brief", Text, nullable=False),
    Column("rule", JSONB, nullable=False),
    Column("timezone", Text, nullable=False, server_default="UTC"),
    Column("use_browser", Boolean, nullable=False, server_default=text("true")),
    Column("private_brief", Boolean, nullable=False, server_default=text("false")),
    Column(
        "permissions",
        JSONB,
        nullable=False,
        # `\:` keeps SQLAlchemy from reading `:null` as a bind parameter
        server_default=text("""'{"actions":[],"browser"\\:null}'::jsonb"""),
    ),
    Column("widget_id", _UUID, _ref("agent_schedules", "widget_id", "widgets.id", "SET NULL")),
    Column(
        "replaces_schedule_id",
        _UUID,
        _ref("agent_schedules", "replaces_schedule_id", "agent_schedules.id", "SET NULL"),
    ),
    Column("job_schedule_ids", ARRAY(Text), nullable=False, server_default=_EMPTY_TEXT_ARRAY),
    Column("due_since", _TIMESTAMP, nullable=False, server_default=func.now()),
    _created_at(),
    _text_enum("agent_schedules", "status", SCHEDULE_STATUSES),
    Index("agent_schedules_agent_id_idx", "agent_id", "status"),
)

agent_tasks = Table(
    "agent_tasks",
    metadata,
    _id(),
    _agent("agent_tasks"),
    _owner("agent_tasks"),
    Column("title", Text, nullable=False),
    Column("prompt", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="queued"),
    Column("result", Text),
    Column("error", Text),
    # dropped in 0007 (Task 16), once the jobs service is gone
    Column("job_run_id", Text),
    Column("source", Text, nullable=False, server_default="chat"),
    Column("widget_id", _UUID, _ref("agent_tasks", "widget_id", "widgets.id", "SET NULL")),
    Column(
        "schedule_id", _UUID, _ref("agent_tasks", "schedule_id", "agent_schedules.id", "SET NULL")
    ),
    Column("used_browser", Boolean, nullable=False, server_default=text("false")),
    Column("actions_taken", JSONB, nullable=False, server_default=_EMPTY_JSON_ARRAY),
    _created_at(),
    Column("finished_at", _TIMESTAMP),
    Column("dispatched_at", _TIMESTAMP),
    Column("dispatch_attempts", Integer, nullable=False, server_default=text("0")),
    _text_enum("agent_tasks", "status", TASK_STATUSES),
    _text_enum("agent_tasks", "source", TASK_SOURCES),
    Index("agent_tasks_agent_id_idx", "agent_id", "created_at"),
    Index("agent_tasks_status_dispatched_at_idx", "status", "dispatched_at"),
    Index("agent_tasks_user_source_created_idx", "user_id", "source", "created_at"),
    Index(
        "agent_tasks_one_active_widget_update",
        "widget_id",
        unique=True,
        postgresql_where=text("status in ('queued', 'running') and widget_id is not null"),
    ),
    Index(
        "agent_tasks_one_active_schedule_run",
        "schedule_id",
        unique=True,
        postgresql_where=text("status in ('queued', 'running') and schedule_id is not null"),
    ),
)

agent_messages = Table(
    "agent_messages",
    metadata,
    _id(),
    # bigserial: the order of a conversation and its paging cursor
    Column("seq", BigInteger, autoincrement=True, nullable=False),
    _agent("agent_messages"),
    _owner("agent_messages"),
    Column("role", Text, nullable=False),
    Column("content", Text, nullable=False, server_default=""),
    Column("display", Text),
    Column("attachments", ARRAY(Text), nullable=False, server_default=_EMPTY_TEXT_ARRAY),
    Column("steps", ARRAY(Text), nullable=False, server_default=_EMPTY_TEXT_ARRAY),
    Column("logins", JSONB, nullable=False, server_default=_EMPTY_JSON_ARRAY),
    Column("cards", JSONB, nullable=False, server_default=_EMPTY_JSON_ARRAY),
    Column("work_log", Text),
    Column("failed", Boolean, nullable=False, server_default=text("false")),
    Column("touched_private_data", Boolean, nullable=False, server_default=text("false")),
    _created_at(),
    _text_enum("agent_messages", "role", MESSAGE_ROLES),
    Index("agent_messages_agent_id_seq_idx", "agent_id", "seq"),
)

agent_approvals = Table(
    "agent_approvals",
    metadata,
    Column("id", _UUID, primary_key=True),
    _agent("agent_approvals"),
    _owner("agent_approvals"),
    Column("decision", Text, nullable=False),
    Column("ok", Boolean),
    Column("message", Text),
    _created_at(),
    _text_enum("agent_approvals", "decision", APPROVAL_DECISIONS),
)

ai_usage = Table(
    "ai_usage",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    _owner("ai_usage"),
    Column("agent_id", _UUID),  # no foreign key: usage outlives the agent
    Column("run_id", _UUID, nullable=False),
    Column("source", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("requests", Integer, nullable=False, server_default=text("0")),
    Column("input_tokens", Integer, nullable=False, server_default=text("0")),
    Column("output_tokens", Integer, nullable=False, server_default=text("0")),
    Column("cached_tokens", Integer, nullable=False, server_default=text("0")),
    Column("reasoning_tokens", Integer, nullable=False, server_default=text("0")),
    _created_at(),
    _text_enum("ai_usage", "source", USAGE_SOURCES),
    _text_enum("ai_usage", "kind", USAGE_KINDS),
    Index("ai_usage_user_id_created_at_idx", "user_id", "created_at"),
)
