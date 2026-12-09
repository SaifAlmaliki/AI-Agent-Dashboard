import { sql } from "drizzle-orm";
import { type AnyPgColumn, bigserial, boolean, index, integer, jsonb, pgTable, serial, text, timestamp, uniqueIndex, uuid } from "drizzle-orm/pg-core";
import type { ActionTaken, ChatCard, LoginRequest } from "@/lib/agent-runtime/protocol";
import type { SchedulePermissions } from "@/lib/schedules/permissions";
import type { ScheduleRule } from "@/lib/schedules/rule";
import type { DashboardAppearance, WidgetAppearance } from "@/lib/widgets/appearance";
import type { WidgetBox } from "@/lib/widgets/layout";
import type { WidgetData, WidgetDesign, WidgetEditField, WidgetSize } from "@/lib/widgets/spec";

/**
 * An account in the app's own auth. Admins create accounts; there is no public sign-up. `id` is generated
 * by the app. `email` is stored lowercased and trimmed. `disabledAt` null means active. `failedSignIns` and
 * `lockedUntil` throttle password guessing.
 */
export const users = pgTable("users", {
  id: text("id")
    .primaryKey()
    .$defaultFn(() => crypto.randomUUID()),
  name: text("name").notNull(),
  email: text("email").notNull().unique(),
  image: text("image"),
  passwordHash: text("password_hash").notNull(),
  /** "operator", "engineer" or "admin". */
  role: text("role").$type<"operator" | "engineer" | "admin">().notNull().default("operator"),
  mustChangePassword: boolean("must_change_password").notNull().default(true),
  disabledAt: timestamp("disabled_at", { withTimezone: true }),
  failedSignIns: integer("failed_sign_ins").notNull().default(0),
  lockedUntil: timestamp("locked_until", { withTimezone: true }),
  createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
  updatedAt: timestamp("updated_at", { withTimezone: true }).defaultNow().notNull(),
  lastSignInAt: timestamp("last_sign_in_at", { withTimezone: true }),
});

/** A sign-in. `id` is the SHA-256 hex of the session token, which only ever lives in the cookie. */
export const sessions = pgTable(
  "sessions",
  {
    id: text("id").primaryKey(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
    expiresAt: timestamp("expires_at", { withTimezone: true }).notNull(),
  },
  (t) => [index("sessions_user_id_idx").on(t.userId)],
);

/**
 * A user's dashboard. Created on first visit via the /dashboard/create wizard.
 * `icon`, `color` and `template` are keys from lib/dashboard-options.ts.
 */
export const dashboards = pgTable(
  "dashboards",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    name: text("name").notNull(),
    icon: text("icon").notNull(),
    color: text("color").notNull(),
    template: text("template").notNull().default("blank"),
    /** The user's background and grid settings (lib/widgets/appearance.ts). Null is the default look. */
    appearance: jsonb("appearance").$type<DashboardAppearance>(),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
    updatedAt: timestamp("updated_at", { withTimezone: true }).defaultNow().notNull(),
  },
  (t) => [index("dashboards_user_id_idx").on(t.userId)],
);

/**
 * A user's AI agent, listed in the sidebar. `avatar` and `color` are keys from lib/agent-options.ts.
 * Every agent runs on the built-in model (lib/agent-runtime/model.ts).
 */
export const agents = pgTable(
  "agents",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    name: text("name").notNull(),
    avatar: text("avatar").notNull(),
    color: text("color").notNull(),
    instructions: text("instructions"),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
    updatedAt: timestamp("updated_at", { withTimezone: true }).defaultNow().notNull(),
  },
  (t) => [index("agents_user_id_idx").on(t.userId)],
);

/**
 * An agent's cloud browser. `contextId` is the Browserbase context that holds its saved logins and
 * outlives every session. `sessionId` is a lease: while set, a session is open or starting, because
 * Browserbase allows only one writer per context. `leaseExpiresAt` frees it if the server dies.
 * `liveViewUrl` gives control of the browser, so it must only reach the agent's owner.
 */
export const agentBrowsers = pgTable("agent_browsers", {
  agentId: uuid("agent_id")
    .primaryKey()
    .references(() => agents.id, { onDelete: "cascade" }),
  userId: text("user_id")
    .notNull()
    .references(() => users.id, { onDelete: "cascade" }),
  contextId: text("context_id").notNull(),
  /** Sites the owner signed in to, as registrable hosts such as github.com. */
  signedInHosts: text("signed_in_hosts").array().notNull().default([]),
  sessionId: text("session_id"),
  /** "agent" or "login". */
  sessionKind: text("session_kind"),
  liveViewUrl: text("live_view_url"),
  currentUrl: text("current_url"),
  leaseExpiresAt: timestamp("lease_expires_at", { withTimezone: true }),
  lastSessionEndedAt: timestamp("last_session_ended_at", { withTimezone: true }),
});

/**
 * A dashboard widget, made by an agent. Design and data are separate columns, so a scheduled update replaces
 * the data and never touches the design. It starts as "proposed", holding the two designs on its chat card, and
 * becomes "active" when the user picks one, which is also what makes picking single-use.
 *
 * `schedule` and `refreshBrief` are its scheduled task, and `jobScheduleIds` are that schedule in CloudHike Jobs.
 * Both private flags keep private data away from web tools: `privateBrief` starts each update with those tools off,
 * and `privateData` keeps the current values out of the next update's prompt.
 */
export const widgets = pgTable(
  "widgets",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    agentId: uuid("agent_id")
      .notNull()
      .references(() => agents.id, { onDelete: "cascade" }),
    /** Null until the user picks a design. */
    dashboardId: uuid("dashboard_id").references(() => dashboards.id, { onDelete: "cascade" }),
    /** "proposed", "active", or "applied" for an edit the user accepted. */
    status: text("status").notNull().default("proposed"),
    /** Set on a proposal that changes an existing widget rather than adding one. Goes when that widget does. */
    editsWidgetId: uuid("edits_widget_id").references((): AnyPgColumn => widgets.id, { onDelete: "cascade" }),
    /** What such an edit changes, out of: title, subtitle, data, design, schedule. */
    editFields: text("edit_fields").array().$type<WidgetEditField[]>(),
    title: text("title").notNull(),
    subtitle: text("subtitle"),
    data: jsonb("data").$type<WidgetData>().notNull(),
    proposedDesigns: jsonb("proposed_designs").$type<WidgetDesign[]>().notNull().default([]),
    chosenDesign: integer("chosen_design"),
    design: jsonb("design").$type<WidgetDesign>(),
    size: text("size").$type<WidgetSize>().notNull().default("medium"),
    /** Its box on the dashboard's 12-column grid (lib/widgets/layout.ts). Null until placed; it then takes the first free spot. */
    layout: jsonb("layout").$type<WidgetBox>(),
    /** The user's restyling on top of the design. Null is the design as picked; resetting the design clears it. */
    appearance: jsonb("appearance").$type<WidgetAppearance>(),
    /** Locked widgets can't be dragged or resized, and others flow around them. */
    locked: boolean("locked").notNull().default(false),
    /** When it updates. */
    schedule: jsonb("schedule").$type<ScheduleRule>(),
    /** False while the user has its updates paused. */
    scheduleEnabled: boolean("schedule_enabled").notNull().default(true),
    /** What each update does. Null means the widget is a snapshot that never updates. */
    refreshBrief: text("refresh_brief"),
    timezone: text("timezone").notNull().default("UTC"),
    privateBrief: boolean("private_brief").notNull().default(false),
    privateData: boolean("private_data").notNull().default(false),
    /** More than one when its times can't share a cron line, such as 8:00 and 18:30. */
    jobScheduleIds: text("job_schedule_ids").array().notNull().default([]),
    dataUpdatedAt: timestamp("data_updated_at", { withTimezone: true }).defaultNow().notNull(),
    /** When an update last started. A widget that's overdue by this gets caught up when someone views it. */
    lastRunAt: timestamp("last_run_at", { withTimezone: true }),
    /** Why the latest update failed, written for the end user. The older data stays on the widget. */
    syncError: text("sync_error"),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
  },
  (t) => [index("widgets_agent_id_idx").on(t.agentId, t.status), index("widgets_dashboard_id_idx").on(t.dashboardId, t.status)],
);

/**
 * A task the user asked to have run on a schedule. Widget updates are scheduled on the widget instead. It starts as
 * "proposed", holding what the agent suggested on its chat card, and becomes "active" only when the user confirms the
 * card, which is also what makes confirming single-use. A one-time schedule ends as "finished".
 *
 * `privateBrief` is decided when it's proposed and can't be lowered from the browser: it starts each run with tools
 * that reach other sites turned off.
 */
export const agentSchedules = pgTable(
  "agent_schedules",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    agentId: uuid("agent_id")
      .notNull()
      .references(() => agents.id, { onDelete: "cascade" }),
    /** "proposed", "active", "declined" or "finished". */
    status: text("status").notNull().default("proposed"),
    /** False while the user has it paused. */
    enabled: boolean("enabled").notNull().default(true),
    title: text("title").notNull(),
    brief: text("brief").notNull(),
    rule: jsonb("rule").$type<ScheduleRule>().notNull(),
    timezone: text("timezone").notNull().default("UTC"),
    useBrowser: boolean("use_browser").notNull().default(true),
    privateBrief: boolean("private_brief").notNull().default(false),
    /** What a run may send or change without asking, which the user confirmed on the form. Empty means it only reports. */
    permissions: jsonb("permissions").$type<SchedulePermissions>().notNull().default({ actions: [], browser: null }),
    /** A widget to refresh after each successful run. */
    widgetId: uuid("widget_id").references(() => widgets.id, { onDelete: "set null" }),
    /** The schedule this takes over from when confirmed. */
    replacesScheduleId: uuid("replaces_schedule_id").references((): AnyPgColumn => agentSchedules.id, { onDelete: "set null" }),
    jobScheduleIds: text("job_schedule_ids").array().notNull().default([]),
    /** The next run counts from here: when it was confirmed or resumed, or its last run. */
    dueSince: timestamp("due_since", { withTimezone: true }).defaultNow().notNull(),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
  },
  (t) => [index("agent_schedules_agent_id_idx").on(t.agentId, t.status)],
);

/** A long agent run that CloudHike Jobs carries out in the background. */
export const agentTasks = pgTable(
  "agent_tasks",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    agentId: uuid("agent_id")
      .notNull()
      .references(() => agents.id, { onDelete: "cascade" }),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    title: text("title").notNull(),
    prompt: text("prompt").notNull(),
    /** "queued", "running", "succeeded" or "failed". */
    status: text("status").notNull().default("queued"),
    result: text("result"),
    /** Written for the end user. */
    error: text("error"),
    jobRunId: text("job_run_id"),
    /** "chat" for work the agent handed off, "widget" for a widget's update, which stays out of the chat and the task list, "schedule" for a run of a scheduled task. */
    source: text("source").notNull().default("chat"),
    widgetId: uuid("widget_id").references(() => widgets.id, { onDelete: "set null" }),
    scheduleId: uuid("schedule_id").references(() => agentSchedules.id, { onDelete: "set null" }),
    /** The run opened the cloud browser. */
    usedBrowser: boolean("used_browser").notNull().default(false),
    /** What a scheduled run sent or changed, so the user can see exactly what happened with nobody watching. */
    actionsTaken: jsonb("actions_taken").$type<ActionTaken[]>().notNull().default([]),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
    finishedAt: timestamp("finished_at", { withTimezone: true }),
  },
  (t) => [
    index("agent_tasks_agent_id_idx").on(t.agentId, t.createdAt),
    // One update at a time per widget, whichever of the schedule, the user or a catch-up asks first.
    uniqueIndex("agent_tasks_one_active_widget_update").on(t.widgetId).where(sql`${t.status} in ('queued', 'running') and ${t.widgetId} is not null`),
    uniqueIndex("agent_tasks_one_active_schedule_run").on(t.scheduleId).where(sql`${t.status} in ('queued', 'running') and ${t.scheduleId} is not null`),
  ],
);

/**
 * One message in the conversation between a user and an agent. Each agent has a single conversation.
 * `seq` gives the order and the paging cursor: timestamps can't, because Postgres keeps microseconds and a JS Date doesn't.
 */
export const agentMessages = pgTable(
  "agent_messages",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    seq: bigserial("seq", { mode: "number" }).notNull(),
    agentId: uuid("agent_id")
      .notNull()
      .references(() => agents.id, { onDelete: "cascade" }),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    /** "user" or "agent". */
    role: text("role").notNull(),
    /** What the model gets. */
    content: text("content").notNull().default(""),
    /** What the chat shows when it differs from `content`, such as "Approved: Gmail: Send email". */
    display: text("display"),
    /** File names only, for now. */
    attachments: text("attachments").array().notNull().default([]),
    /** Labels of the tools used for this reply. */
    steps: text("steps").array().notNull().default([]),
    logins: jsonb("logins").$type<LoginRequest[]>().notNull().default([]),
    /** Approval cards keep their sealed token here. It must only reach the browser through rca-api's message page (`GET /v1/agents/{id}/messages`). */
    cards: jsonb("cards").$type<ChatCard[]>().notNull().default([]),
    /** Public tool results for the model. Never sent to the browser. */
    workLog: text("work_log"),
    /** A failure notice: shown in the chat but not sent to the model. */
    failed: boolean("failed").notNull().default(false),
    /** The run behind this reply read an app or a signed-in site, so the history now holds private data. */
    touchedPrivateData: boolean("touched_private_data").notNull().default(false),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
  },
  (t) => [index("agent_messages_agent_id_seq_idx").on(t.agentId, t.seq)],
);

/**
 * The user's answer to an approval card. The primary key makes each approval usable once, however often
 * the card is reloaded. An "approved" row with `ok` null means the run started and its outcome is unknown.
 */
export const agentApprovals = pgTable("agent_approvals", {
  id: uuid("id").primaryKey(),
  agentId: uuid("agent_id")
    .notNull()
    .references(() => agents.id, { onDelete: "cascade" }),
  userId: text("user_id")
    .notNull()
    .references(() => users.id, { onDelete: "cascade" }),
  /** "approved" or "declined". */
  decision: text("decision").notNull(),
  ok: boolean("ok"),
  /** Written for the end user. */
  message: text("message"),
  createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
});

/**
 * Tokens one agent run used, one row per kind of model call and model: "agent" (the agent's model),
 * "browser" (the cloud browser's model) and "web_search". `agentId` has no foreign key, so usage
 * outlives a deleted agent. `source` is chat, task, widget or schedule.
 */
export const aiUsage = pgTable(
  "ai_usage",
  {
    id: bigserial("id", { mode: "number" }).primaryKey(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    agentId: uuid("agent_id"),
    runId: uuid("run_id").notNull(),
    source: text("source").notNull(),
    kind: text("kind").notNull(),
    model: text("model").notNull(),
    requests: integer("requests").notNull().default(0),
    inputTokens: integer("input_tokens").notNull().default(0),
    outputTokens: integer("output_tokens").notNull().default(0),
    cachedTokens: integer("cached_tokens").notNull().default(0),
    reasoningTokens: integer("reasoning_tokens").notNull().default(0),
    createdAt: timestamp("created_at", { withTimezone: true }).defaultNow().notNull(),
  },
  (t) => [index("ai_usage_user_id_created_at_idx").on(t.userId, t.createdAt)],
);

export type User = typeof users.$inferSelect;
export type NewUser = typeof users.$inferInsert;

export type Session = typeof sessions.$inferSelect;

export type Dashboard = typeof dashboards.$inferSelect;
export type NewDashboard = typeof dashboards.$inferInsert;

export type Widget = typeof widgets.$inferSelect;
export type AgentSchedule = typeof agentSchedules.$inferSelect;
export type AgentTask = typeof agentTasks.$inferSelect;

export type Agent = typeof agents.$inferSelect;
export type NewAgent = typeof agents.$inferInsert;
