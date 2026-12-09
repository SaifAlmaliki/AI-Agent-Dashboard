"""app tables in schema public, exactly as db/schema.ts defined them (converted from drizzle-kit)

Revision ID: 0002
Revises:

Branch "app": independent of branch "twin" (0001), because it needs plain Postgres only (no TimescaleDB).
`alembic upgrade heads` runs both; `alembic upgrade app@head` only this one.
"""
# ruff: noqa: E501  (the SQL is kept as drizzle-kit wrote it)

from alembic import op

revision = "0002"
down_revision = None
branch_labels = ("app",)
depends_on = None

# Output of `drizzle-kit export --dialect postgresql --schema ./db/schema.ts` (drizzle-kit 0.31), one
# statement per entry. `drizzle-kit push` created these tables in existing deployments (CloudHike); adopt
# those with `alembic stamp app@head` after checking that they match (CLAUDE.md, Known Issues).
# The one change: `\\:` in the agent_schedules.permissions default, so that SQLAlchemy does not read
# `:null` as a bind parameter. The database sees a plain `:`.
TABLES = [
    """
    CREATE TABLE "agent_approvals" (
        "id" uuid PRIMARY KEY NOT NULL,
        "agent_id" uuid NOT NULL,
        "user_id" text NOT NULL,
        "decision" text NOT NULL,
        "ok" boolean,
        "message" text,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
    """
    CREATE TABLE "agent_browsers" (
        "agent_id" uuid PRIMARY KEY NOT NULL,
        "user_id" text NOT NULL,
        "context_id" text NOT NULL,
        "signed_in_hosts" text[] DEFAULT '{}' NOT NULL,
        "session_id" text,
        "session_kind" text,
        "live_view_url" text,
        "current_url" text,
        "lease_expires_at" timestamp with time zone,
        "last_session_ended_at" timestamp with time zone
    )
    """,
    """
    CREATE TABLE "agent_messages" (
        "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
        "seq" bigserial NOT NULL,
        "agent_id" uuid NOT NULL,
        "user_id" text NOT NULL,
        "role" text NOT NULL,
        "content" text DEFAULT '' NOT NULL,
        "display" text,
        "attachments" text[] DEFAULT '{}' NOT NULL,
        "steps" text[] DEFAULT '{}' NOT NULL,
        "logins" jsonb DEFAULT '[]'::jsonb NOT NULL,
        "cards" jsonb DEFAULT '[]'::jsonb NOT NULL,
        "work_log" text,
        "failed" boolean DEFAULT false NOT NULL,
        "touched_private_data" boolean DEFAULT false NOT NULL,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
    """
    CREATE TABLE "agent_schedules" (
        "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
        "user_id" text NOT NULL,
        "agent_id" uuid NOT NULL,
        "status" text DEFAULT 'proposed' NOT NULL,
        "enabled" boolean DEFAULT true NOT NULL,
        "title" text NOT NULL,
        "brief" text NOT NULL,
        "rule" jsonb NOT NULL,
        "timezone" text DEFAULT 'UTC' NOT NULL,
        "use_browser" boolean DEFAULT true NOT NULL,
        "private_brief" boolean DEFAULT false NOT NULL,
        "permissions" jsonb DEFAULT '{"actions":[],"browser"\\:null}'::jsonb NOT NULL,
        "widget_id" uuid,
        "replaces_schedule_id" uuid,
        "job_schedule_ids" text[] DEFAULT '{}' NOT NULL,
        "due_since" timestamp with time zone DEFAULT now() NOT NULL,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
    """
    CREATE TABLE "agent_tasks" (
        "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
        "agent_id" uuid NOT NULL,
        "user_id" text NOT NULL,
        "title" text NOT NULL,
        "prompt" text NOT NULL,
        "status" text DEFAULT 'queued' NOT NULL,
        "result" text,
        "error" text,
        "job_run_id" text,
        "source" text DEFAULT 'chat' NOT NULL,
        "widget_id" uuid,
        "schedule_id" uuid,
        "used_browser" boolean DEFAULT false NOT NULL,
        "actions_taken" jsonb DEFAULT '[]'::jsonb NOT NULL,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL,
        "finished_at" timestamp with time zone
    )
    """,
    """
    CREATE TABLE "agents" (
        "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
        "user_id" text NOT NULL,
        "name" text NOT NULL,
        "avatar" text NOT NULL,
        "color" text NOT NULL,
        "instructions" text,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL,
        "updated_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
    """
    CREATE TABLE "ai_usage" (
        "id" bigserial PRIMARY KEY NOT NULL,
        "user_id" text NOT NULL,
        "agent_id" uuid,
        "run_id" uuid NOT NULL,
        "source" text NOT NULL,
        "kind" text NOT NULL,
        "model" text NOT NULL,
        "requests" integer DEFAULT 0 NOT NULL,
        "input_tokens" integer DEFAULT 0 NOT NULL,
        "output_tokens" integer DEFAULT 0 NOT NULL,
        "cached_tokens" integer DEFAULT 0 NOT NULL,
        "reasoning_tokens" integer DEFAULT 0 NOT NULL,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
    """
    CREATE TABLE "dashboards" (
        "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
        "user_id" text NOT NULL,
        "name" text NOT NULL,
        "icon" text NOT NULL,
        "color" text NOT NULL,
        "template" text DEFAULT 'blank' NOT NULL,
        "appearance" jsonb,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL,
        "updated_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
    """
    CREATE TABLE "sessions" (
        "id" text PRIMARY KEY NOT NULL,
        "user_id" text NOT NULL,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL,
        "expires_at" timestamp with time zone NOT NULL
    )
    """,
    """
    CREATE TABLE "users" (
        "id" text PRIMARY KEY NOT NULL,
        "name" text NOT NULL,
        "email" text NOT NULL,
        "image" text,
        "password_hash" text NOT NULL,
        "role" text DEFAULT 'member' NOT NULL,
        "must_change_password" boolean DEFAULT true NOT NULL,
        "disabled_at" timestamp with time zone,
        "failed_sign_ins" integer DEFAULT 0 NOT NULL,
        "locked_until" timestamp with time zone,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL,
        "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
        "last_sign_in_at" timestamp with time zone,
        CONSTRAINT "users_email_unique" UNIQUE("email")
    )
    """,
    """
    CREATE TABLE "widgets" (
        "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
        "user_id" text NOT NULL,
        "agent_id" uuid NOT NULL,
        "dashboard_id" uuid,
        "status" text DEFAULT 'proposed' NOT NULL,
        "edits_widget_id" uuid,
        "edit_fields" text[],
        "title" text NOT NULL,
        "subtitle" text,
        "data" jsonb NOT NULL,
        "proposed_designs" jsonb DEFAULT '[]'::jsonb NOT NULL,
        "chosen_design" integer,
        "design" jsonb,
        "size" text DEFAULT 'medium' NOT NULL,
        "layout" jsonb,
        "appearance" jsonb,
        "locked" boolean DEFAULT false NOT NULL,
        "schedule" jsonb,
        "schedule_enabled" boolean DEFAULT true NOT NULL,
        "refresh_brief" text,
        "timezone" text DEFAULT 'UTC' NOT NULL,
        "private_brief" boolean DEFAULT false NOT NULL,
        "private_data" boolean DEFAULT false NOT NULL,
        "job_schedule_ids" text[] DEFAULT '{}' NOT NULL,
        "data_updated_at" timestamp with time zone DEFAULT now() NOT NULL,
        "last_run_at" timestamp with time zone,
        "sync_error" text,
        "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
    """,
]

FOREIGN_KEYS_AND_INDEXES = [
    """ALTER TABLE "agent_approvals" ADD CONSTRAINT "agent_approvals_agent_id_agents_id_fk" FOREIGN KEY ("agent_id") REFERENCES "public"."agents"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_approvals" ADD CONSTRAINT "agent_approvals_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_browsers" ADD CONSTRAINT "agent_browsers_agent_id_agents_id_fk" FOREIGN KEY ("agent_id") REFERENCES "public"."agents"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_browsers" ADD CONSTRAINT "agent_browsers_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_messages" ADD CONSTRAINT "agent_messages_agent_id_agents_id_fk" FOREIGN KEY ("agent_id") REFERENCES "public"."agents"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_messages" ADD CONSTRAINT "agent_messages_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_schedules" ADD CONSTRAINT "agent_schedules_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_schedules" ADD CONSTRAINT "agent_schedules_agent_id_agents_id_fk" FOREIGN KEY ("agent_id") REFERENCES "public"."agents"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_schedules" ADD CONSTRAINT "agent_schedules_widget_id_widgets_id_fk" FOREIGN KEY ("widget_id") REFERENCES "public"."widgets"("id") ON DELETE set null ON UPDATE no action""",
    """ALTER TABLE "agent_schedules" ADD CONSTRAINT "agent_schedules_replaces_schedule_id_agent_schedules_id_fk" FOREIGN KEY ("replaces_schedule_id") REFERENCES "public"."agent_schedules"("id") ON DELETE set null ON UPDATE no action""",
    """ALTER TABLE "agent_tasks" ADD CONSTRAINT "agent_tasks_agent_id_agents_id_fk" FOREIGN KEY ("agent_id") REFERENCES "public"."agents"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_tasks" ADD CONSTRAINT "agent_tasks_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "agent_tasks" ADD CONSTRAINT "agent_tasks_widget_id_widgets_id_fk" FOREIGN KEY ("widget_id") REFERENCES "public"."widgets"("id") ON DELETE set null ON UPDATE no action""",
    """ALTER TABLE "agent_tasks" ADD CONSTRAINT "agent_tasks_schedule_id_agent_schedules_id_fk" FOREIGN KEY ("schedule_id") REFERENCES "public"."agent_schedules"("id") ON DELETE set null ON UPDATE no action""",
    """ALTER TABLE "agents" ADD CONSTRAINT "agents_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "ai_usage" ADD CONSTRAINT "ai_usage_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "dashboards" ADD CONSTRAINT "dashboards_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "sessions" ADD CONSTRAINT "sessions_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "widgets" ADD CONSTRAINT "widgets_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "widgets" ADD CONSTRAINT "widgets_agent_id_agents_id_fk" FOREIGN KEY ("agent_id") REFERENCES "public"."agents"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "widgets" ADD CONSTRAINT "widgets_dashboard_id_dashboards_id_fk" FOREIGN KEY ("dashboard_id") REFERENCES "public"."dashboards"("id") ON DELETE cascade ON UPDATE no action""",
    """ALTER TABLE "widgets" ADD CONSTRAINT "widgets_edits_widget_id_widgets_id_fk" FOREIGN KEY ("edits_widget_id") REFERENCES "public"."widgets"("id") ON DELETE cascade ON UPDATE no action""",
    """CREATE INDEX "agent_messages_agent_id_seq_idx" ON "agent_messages" USING btree ("agent_id","seq")""",
    """CREATE INDEX "agent_schedules_agent_id_idx" ON "agent_schedules" USING btree ("agent_id","status")""",
    """CREATE INDEX "agent_tasks_agent_id_idx" ON "agent_tasks" USING btree ("agent_id","created_at")""",
    """CREATE UNIQUE INDEX "agent_tasks_one_active_widget_update" ON "agent_tasks" USING btree ("widget_id") WHERE "agent_tasks"."status" in ('queued', 'running') and "agent_tasks"."widget_id" is not null""",
    """CREATE UNIQUE INDEX "agent_tasks_one_active_schedule_run" ON "agent_tasks" USING btree ("schedule_id") WHERE "agent_tasks"."status" in ('queued', 'running') and "agent_tasks"."schedule_id" is not null""",
    """CREATE INDEX "agents_user_id_idx" ON "agents" USING btree ("user_id")""",
    """CREATE INDEX "ai_usage_user_id_created_at_idx" ON "ai_usage" USING btree ("user_id","created_at")""",
    """CREATE INDEX "dashboards_user_id_idx" ON "dashboards" USING btree ("user_id")""",
    """CREATE INDEX "sessions_user_id_idx" ON "sessions" USING btree ("user_id")""",
    """CREATE INDEX "widgets_agent_id_idx" ON "widgets" USING btree ("agent_id","status")""",
    """CREATE INDEX "widgets_dashboard_id_idx" ON "widgets" USING btree ("dashboard_id","status")""",
]


def upgrade() -> None:
    for statement in TABLES + FOREIGN_KEYS_AND_INDEXES:
        op.execute(statement)
    # blyzk_app gets read/write on every new table in public through default privileges
    # (infra/db/grants.sql). The migration bookkeeping is not its business.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'blyzk_app') THEN
                REVOKE ALL ON TABLE public.alembic_version FROM blyzk_app;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # Children first: no CASCADE, so nothing outside these tables can disappear by accident.
    for table in (
        "agent_tasks",
        "agent_schedules",
        "widgets",
        "agent_messages",
        "agent_approvals",
        "agent_browsers",
        "ai_usage",
        "dashboards",
        "agents",
        "sessions",
        "users",
    ):
        op.execute(f'DROP TABLE IF EXISTS "{table}"')
