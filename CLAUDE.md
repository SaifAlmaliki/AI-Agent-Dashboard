# CLAUDE.md — blyzk (AI Agentic Dashboard)

@AGENTS.md

> **Read this first. Do NOT scan the whole repo.** This file is the source of truth for structure,
> stack and progress. Only open the specific files a task needs. Never read `components/ui/*` in bulk —
> they are stock shadcn components; open one only when editing or debugging it.
>
> **Keep it current:** after any change that adds/removes files, routes, tables, env vars or deps,
> update the relevant section below and add a line to the Progress Log. Keep entries terse.

## Stack
- **Next.js 16.2** (App Router, RSC) + **React 19.2** + **TypeScript 5** (strict). Next 16 has breaking
  changes — check `node_modules/next/dist/docs/` (`01-app/`, `03-architecture/`) before using unfamiliar APIs.
- **Tailwind CSS 4.2** (CSS-first config in `app/globals.css`, no tailwind.config) + `tw-animate-css`
- **shadcn/ui** style `base-nova`, built on **@base-ui/react** (not Radix), icons: `lucide-react`
- **Drizzle ORM 0.45** + `postgres` driver → PostgreSQL, as a query library only. **One database (`blyzk`), one migration tool: Alembic** (`services/rca-service/alembic`; schema `public` = app tables, `twin` = plant tables). Roles: `blyzk_owner` (runs migrations) and `blyzk_api` (the one login of every backend program: DML on `twin` and `public`, no DDL, no `alembic_version`; this app uses it too until FastAPI is the only database client). No drizzle-kit.
- **Plant twin (`services/rca-service`)**: Python 3.11+ with `uv`, FastAPI + uvicorn, Pydantic v2, SQLAlchemy async + asyncpg, Alembic, `aiomqtt` (MQTT ingest, internal bus), `asyncua` (read-only OPC UA), DuckDB + pyarrow (CSV replay), PyJWT, structlog; tests with pytest, lint with ruff. Docker Compose stack: TimescaleDB (`timescale/timescaledb-ha:pg17`), Mosquitto, the rca containers. Read-only: no plant write path. Details in `services/rca-service/README.md`, design in `docs/rca/PLAN.md`.
- **CloudHike.dev** — hosted Postgres + Jobs. Project
  `ai-agentic-dashboard` (id ac95f51a-55d4-447d-af54-3da554f19571), env `production`. MCP server `cloudhike`.
- **In-app auth** (rca-api `domains/auth`, `lib/api/auth.ts`, `lib/session.ts`): email + password, scrypt hashes, sessions in the DB (cookie holds a random token, only its SHA-256 is stored; 7-day sliding). Next.js calls `POST /v1/auth/sign-in`, `GET /v1/auth/session` etc. through `lib/api/client.ts`; the session cookie value is the bearer.
  B2B: one installation per client company. No public sign-up: admins create accounts (roles `admin` / `member`); the first admin comes from `npm run create-admin` or the setup wizard.
- **OpenAI Agents SDK** (`@openai/agents`, `openai`, `zod`): agent runtime. Every agent runs through **OpenRouter**
  (`OPENROUTER_API_KEY`, model `OPENROUTER_MODEL`, default `anthropic/claude-sonnet-5.5`) on OpenRouter's Responses API (`lib/agent-runtime/model.ts`).
  No user-supplied models or keys. Web search uses OpenRouter's `openrouter:web_search` tool. The cloud browser uses the same key and model.
  `undici` (connection-time address checks), `parse5` (webpage text)
- **Browserbase** cloud browser: `@browserbasehq/sdk` + `@browserbasehq/stagehand` pinned to 3.7.3 (v4 needs Node 22.18+ and an uploaded extension).
- **Composio** (`@composio/core`): users' connections to 26 apps (incl. social: LinkedIn, Reddit, Instagram, Facebook, YouTube, Pinterest); agents reach them over Composio's hosted MCP (session per run). Connection state lives in Composio, not our DB.
- **CloudHike Jobs** runs long agent tasks and cron schedules by calling signed public routes.
- **react-grid-layout 2.x**: the dashboard's drag/resize grid (12 cols, corner handles, collision + compaction). Its CSS isn't imported; the look is in globals.css.
- Others: `recharts` (charts), `shiki` (syntax highlight), `next-themes`, `date-fns`, `cmdk`,
  `embla-carousel-react`, `react-day-picker`, `react-resizable-panels`, `input-otp`
- Path alias: `@/*` → project root

## Scripts
`npm run dev` · `build` · `start` · `lint` · `test` (node --test over `lib/**/*.test.ts`) · `create-admin` (flags `--name --email --password`; prints a generated password if omitted) · `db:migrate` (`docker compose run --rm migrate`: `alembic upgrade heads` as `blyzk_owner`) · `rca:types` (regenerates lib/api/types.ts from services/rca-service/openapi.json)
Plant stack: `scripts\dev-replay.ps1 [-Speed 10]` (Windows) or `make replay` / `make up` in services/rca-service: compose up + CSV replay. Python checks from services/rca-service: `uv run ruff check src tests` · `uv run pytest -q` (unit) · `uv run pytest -m integration -q` (needs the test containers, see its README) · `uv run python -m rca.api.export_openapi` (then `npm run rca:types`). Dev token: `docker compose exec -T rca-api python -m rca.core.auth dev-token`.

## Env vars (`.env`, template in `.env.example`)
`.env`: `NEXT_PUBLIC_APP_URL` · `.env.local` (secrets, from CloudHike `get_environment`): `DATABASE_URL` (app; on a laptop `postgresql://blyzk_api:…@127.0.0.1:5432/blyzk`),
`DIRECT_URL` (optional, not in the example; the setup wizard's migration step and `create-admin` prefer/fall back to it), no auth keys (sign-in is in-app),
`OPENROUTER_API_KEY` (agents, web search, cloud browser), `OPENROUTER_MODEL` (default `anthropic/claude-sonnet-5.5`), `AGENT_SECRETS_KEY` (seals approval-card tokens;
32 bytes base64), `BROWSERBASE_API_KEY`,
`COMPOSIO_API_KEY` (project key `ak_`; a consumer key `ck_` is refused because it's one person's accounts), `CLOUDHIKE_CLIENT_ID`/`CLOUDHIKE_CLIENT_SECRET` (optional, setup's one-click connect), `JOBS_API_URL`, `JOBS_API_KEY`, `JOBS_TIMEOUT_SECONDS` (optional; default 300, max 1800), `JOBS_TARGET_URL` (optional public URL; jobs are off on localhost without it)
Plant (server-side only, never `NEXT_PUBLIC_`): `RCA_API_URL` (rca-api base URL, `http://127.0.0.1:8080` on a laptop), `RCA_WS_PUBLIC_URL` (WebSocket URL the browser opens, read at request time), `RCA_SHARED_SECRET` (HS256 secret, ≥ 32 chars, must equal the one in `services/rca-service/.env`).
The rca-service and compose variables (`MQTT_*` in `infra/env/ingest.env`, `OPCUA_*` in `collector.env`, `REPLAY_BROKER_*` in `replay.env`, `TWIN_*`, `BUS_*`, `RETENTION_DAYS`, passwords in `infra/env/*.env`) are listed in `services/rca-service/README.md` and its `.env.example`.

## File Map
```
app/
  layout.tsx                         Root layout; fonts Plus Jakarta Sans (--font-jakarta → font-sans/heading)
                                     + Geist Mono (--font-geist-mono → font-mono); title template
  page.tsx                           Not configured (no DATABASE_URL) → <SetupScreen>; else knowledge-twin landing: hero image, plant-source strip, features, how it works,
                                     line/maintenance/quality cards, safety, FAQ (<details>), CTA, footer; CTA → /dashboard if signed in
  globals.css                        Tailwind v4 imports, @theme tokens, BLUE theme light/dark vars (primary #2563eb),
                                     radius .875rem, `bg-dots` utility, `animate-float` / `animate-marquee` (landing)
  setup/page.tsx                     /setup: first-time setup again (dev + localhost only; 404 elsewhere once configured)
  setup/actions.ts                   Setup Server Actions (all dev + localhost only): connect with a workspace key, list/create CloudHike project,
                                     deploy postgres(+jobs), poll status, merge the project's .env into .env.local, run `uv run alembic upgrade app@head` in services/rca-service (app tables only, plain Postgres is enough; MIGRATION_DATABASE_URL from DIRECT_URL || DATABASE_URL), save API keys, create the first admin (refused once an admin exists)
  api/setup/cloudhike/start, callback  "Connect to CloudHike" OAuth: start sets a state cookie → cloudhike.dev/connect; callback checks state,
                                     exchanges the code, keeps the token in an httpOnly cookie (2h), back to /setup?setup=…
  (auth)/actions.ts                  Server Actions: signInAction (generic error, lockout after 5 wrong → 15 min, disabled users refused), signOutAction
  (auth)/layout.tsx                  Split screen: form left, blue showcase panel right (lg+); redirects if signed in, or to / if not configured
  (auth)/sign-in                     Page → <AuthForm> (email/password only; no sign-up page)
  change-password/page.tsx, actions.ts  Forced (and voluntary) password change; the only page a mustChangePassword user can use. Revokes their other sessions
  dashboard/(workspace)/layout.tsx   App shell (requireUser; no dashboard → /dashboard/create): SidebarProvider
                                     (sidebar_state cookie) + <AppSidebar agents> + <DashboardHeader>
  dashboard/(workspace)/page.tsx     /dashboard: <DashboardCanvas> (background, title, Customize, <WidgetGrid>)
  dashboard/(workspace)/apps/page.tsx  Apps page: all apps, status, search/filter, details dialog with connect/disconnect
  dashboard/apps/connected/page.tsx  Where an app's sign-in returns to; closes itself (outside the shell)
  dashboard/(workspace)/agents/[agentId]/page.tsx  Agent page: chat + config panel (sheet below lg); 404 if not the user's agent
  dashboard/(workspace)/settings/    layout (heading, <SettingsNav>), page → redirects to usage; tabs Usage, Account, Users (admins only)
    usage/page.tsx                   ?range=7|30|90: token usage report → <UsageView>
    account/page.tsx                 Own name, email + <ChangePasswordForm> (current + new password; signs out other devices)
    users/page.tsx, actions.ts       Admin only (requireAdmin; members get 404): <UsersTable> + <AddUserDialog>. Actions: add, reset password, set role, enable/disable, delete (+ outside cleanup warnings), generate password
                                     /dashboard/settings/plan redirects to usage (the plan page was removed)
  dashboard/actions.ts               selectDashboardAction(id) → sets active_dashboard cookie (ownership checked);
                                     createAgentAction(input) → validate, insert (no model choice), revalidatePath /dashboard layout;
                                     updateAgentAction(id, {name?,avatar?,instructions?}) → same, owner-scoped update
                                     deleteAgentAction(id) → owner-scoped delete (lib/agents-delete.ts); usage rows stay
  api/agents/[agentId]/chat/route.ts POST {content,attachments,display,useBrowser} → saves the message, runs the agent on the saved history, streams NDJSON events, saves the reply (own auth check, not under proxy)
  api/agents/[agentId]/messages/route.ts  GET a page of saved messages (10); ?before=<seq> for older; DELETE clears the chat (New chat)
  api/agents/[agentId]/browser/route.ts  GET status + live view URL (owner only); DELETE signs out of all sites
  api/agents/[agentId]/browser/login/route.ts  POST holds a sign-in session open as a stream; DELETE finishes it (saves the login)
  api/agents/[agentId]/apps/approve/route.ts  POST answers a card from a sealed token: runs the approved action without the model (once only), or declines
  api/apps/route.ts                  GET the user's connections
  api/apps/[app]/route.ts            GET status (polled while connecting), POST start connecting (returns sign-in URL), DELETE disconnect
  api/agents/[agentId]/tasks/route.ts    GET latest background tasks (also marks tasks whose job died as failed)
  api/jobs/agent-tasks/route.ts      POST from CloudHike Jobs (HMAC signature checked): runs a queued task or a widget update, saves the result; all three Jobs routes skip disabled users
  api/jobs/widget-refresh/route.ts   POST from a widget's cron schedule in Jobs (signature checked): runs its update; a widget that's gone or paused, or a run delivered twice, is skipped
  api/jobs/scheduled-task/route.ts   POST from a scheduled task's cron schedule in Jobs (signature checked): same skips, plus proposed and finished ones
  api/agents/[agentId]/schedules/route.ts  GET the panel's Scheduling data (?runs= for more history); also clears dead runs and, without Jobs, starts what's due
  api/schedules/[scheduleId]/route.ts  PATCH {enabled} or the full edit; DELETE (also removes it from Jobs; runs stay in the history)
  api/schedules/[scheduleId]/confirm/route.ts  POST answers the chat's card: confirm (with the user's edits) or decline; the only way a schedule starts (single-use)
  api/schedules/[scheduleId]/run/route.ts  POST "Run now"
  api/widgets/[widgetId]/schedule/route.ts  PATCH {rule,timezone,enabled,announce}: change or pause a widget's updates
  api/widgets/route.ts               GET ?agentId= or ?dashboardId=: live widgets (polled); also catches up overdue ones
  api/widgets/[widgetId]/route.ts    PATCH {size?, appearance? (null resets), locked?}; DELETE (also removes its Jobs schedule)
  api/widgets/[widgetId]/duplicate/route.ts  POST {layout}: copies a live widget (own Jobs schedule; counts toward the per-agent cap)
  api/dashboards/[dashboardId]/layout/route.ts  PUT {items:[{id,box}]}: saves moved/resized boxes (+ size bucket), owner + dashboard scoped
  api/dashboards/[dashboardId]/appearance/route.ts  PATCH {appearance|null}: dashboard background, pattern, auto-arrange
  api/widgets/[widgetId]/refresh/route.ts  POST "Update now"
  api/widgets/[widgetId]/select/route.ts   POST {design}: activates at Medium on the active dashboard, starts the schedule; or applies an edit proposal to its widget (single-use)
  dashboard/create/page.tsx          Wizard host; onboarding (sign-out) or "Back to dashboard" if user has one
  dashboard/create/actions.ts        createDashboardAction({name,icon,color,template}) → insert, make active, redirect
proxy.ts                             Next 16 proxy: not configured (no RCA_API_URL) → / (setup); /dashboard/* and /change-password without session cookie → /sign-in (optimistic); refreshes the cookie's 7-day maxAge
scripts/create-admin.ts              `npm run create-admin`: plain Node script (no `@/` imports); creates the first admin, or promotes an existing email after a y/N prompt
db/
  index.ts                           `db` = drizzle(postgres-js, schema), created on first use (so setup's new DATABASE_URL works without a restart); re-exports schema
  schema.ts                          public.users(id text = generated uuid, name, email unique (lowercased), image, passwordHash (scrypt), role admin|member,
                                     mustChangePassword, disabledAt, failedSignIns, lockedUntil, createdAt, updatedAt, lastSignInAt),
                                     sessions(id = SHA-256 of the cookie token, userId→users.id cascade, createdAt, expiresAt),
                                     dashboards(id uuid, userId→users.id, name, icon, color, template='blank', appearance?,
                                     createdAt, updatedAt),
                                     agents(id uuid, userId→users.id, name, avatar, color, instructions?, createdAt, updatedAt),
                                     ai_usage(id, userId, agentId (no FK), runId, source chat|task|widget|schedule, kind agent|browser|web_search, model, requests, input/output/cached/reasoningTokens, createdAt),
                                     agent_browsers(agentId pk, userId, contextId, signedInHosts[], sessionId lease, sessionKind, liveViewUrl,
                                     currentUrl, leaseExpiresAt, lastSessionEndedAt),
                                     widgets(id, userId, agentId, dashboardId?, status proposed|active|applied, editsWidgetId?, editFields[], title, subtitle, data, proposedDesigns, chosenDesign, design, size, layout? {x,y,w,h}, appearance?, locked, schedule (ScheduleRule), scheduleEnabled,
                                     refreshBrief, timezone, privateBrief, privateData, jobScheduleIds[], dataUpdatedAt, lastRunAt, syncError, createdAt),
                                     agent_schedules(id, userId, agentId, status proposed|active|declined|finished, enabled, title, brief, rule, timezone, useBrowser, privateBrief, permissions, widgetId? (refreshed after each run), replacesScheduleId?, jobScheduleIds[], dueSince, createdAt),
                                     agent_tasks(id, agentId, userId, title, prompt, status, result, error, jobRunId, source chat|widget|schedule, widgetId?, scheduleId?, usedBrowser, actionsTaken, createdAt, finishedAt; one active run per widget and per schedule),
                                     agent_messages(id, seq = order + cursor, agentId, userId, role, content, display, attachments[], steps[], logins, cards, workLog, failed, touchedPrivateData, createdAt),
                                     agent_approvals(id = card id, agentId, userId, decision, ok, message, createdAt).
                                     Typed query layer only: the tables are created by Alembic migration 0002_app_schema (converted from drizzle-kit's export). Change a table = edit this file AND add an Alembic migration (hand-written SQL in services/rca-service/alembic/versions/)
lib/
  setup/status.ts                    isAppConfigured (RCA_API_URL), hasActiveAdmin, readSetupStatus (booleans only, never values), canRunSetup (dev + loopback host), requestOrigin
  setup/env-file.ts                  parseDotenv, updateEnvLocal (replaces keys in place, keeps the rest, blank = keep), generatedDefaults (AGENT_SECRETS_KEY, APP_URL, OPENROUTER_MODEL)
  setup/cloudhike-api.ts             CloudHike workspace API (/api/v1 projects, services, env) + Connect OAuth (BUNDLED_CONNECT_APP, or CLOUDHIKE_CLIENT_ID/SECRET), setup token cookie
  usage/meter.ts                     createUsageMeter: per-run token totals (SDK Usage, Stagehand metrics, web search response.usage)
  usage/store.ts                     recordUsage (end of every run), getUsageReport (totals, daily UTC, by agent/model/source/kind, activity)
  usage/format.ts                    formatTokens
  apps/catalog.ts                    Client-safe: APPS (26, all Composio-managed sign-in), categories, findApp, appForAction, actionLabel, status types. Add apps here
  apps/composio.ts                   Server: getAppsSetupIssue, getAppConnections/getAppConnection, startAppConnection, disconnectApp, disconnectAllApps(userId) (used when an admin deletes a user), AppsError
  auth/password.ts                   scrypt hashPassword/verifyPassword, passwordProblem (8–128 chars), generatePassword
  auth/policy.ts                     normalizeEmail, lockout (5 wrong → 15 min), afterFailedSignIn/isLocked, checkUserChange (admins can't demote/disable/delete themselves or the last active admin)
  auth/sessions.ts                   revokeUserSessions(userId) only (Drizzle; Task 5 moves it to rca-api and deletes the file)
  auth/users.ts                      UserInputError, createUser, countUsers, countActiveAdmins, isUserActive
  auth/delete-user.ts                deleteUser: removes agents' Jobs schedules + cloud browser logins + Composio connections (best effort, returns warnings), then the user row (everything else cascades)
  auth/*.test.ts                     `npm test` unit tests (password, policy, tokens)
  session.ts                         HTTP-only `session_token` cookie: setSessionCookie/clearSessionCookie, getApiAuth() (cookie → bearer), requireApiAuth(), getSession() (null while a password change is pending), getSessionAllowingPasswordChange (= rca-api `GET /v1/auth/session`; 401 → null, other failures throw ApiError), requireUser(), requireAdmin() (404 unless `users.manage`)
  auth-constants.ts                  SESSION_COOKIE (edge-safe, used by proxy)
  dashboards.ts                      getUserDashboards / getUserDashboard (first) / getActiveDashboard (cookie
                                     `active_dashboard`, falls back to first) — cached; setActiveDashboardCookie
  dashboard-options.ts               DASHBOARD_ICONS / DASHBOARD_COLORS (literal Tailwind classes) / DASHBOARD_TEMPLATES
                                     (blank, creator, daily, business, developer, marketing) + key guards
  agents.ts                          getUserAgents(userId) — newest first, cached per request, omits legacy model columns; getUserAgent(userId, id)
  agents-delete.ts                   deleteOwnedAgent: cascades chat, widgets, schedules, tasks, approvals, browser row; then removes Jobs schedules and the Browserbase context. Usage rows stay
  agent-tasks.ts                     startAgentTask, claimTask, finishTask (also adds the result to the chat), getAgentTasks (background tasks on CloudHike Jobs)
  agent-messages.ts                  Saved conversation: saveUserMessage, saveAgentReply, saveTaskMessage, getMessagePage (10 at a time; strips tokens and work logs),
                                     getModelHistory (latest 50 messages / 200k chars), claimApproval, recordApprovalResult, clearConversation
  jobs.ts                            CloudHike Jobs client: areJobsAvailable, startJobRun, getJobRun, createJobSchedule, setJobScheduleEnabled, deleteJobSchedule, verifyJobSignature
  schedules/rule.ts                  Client-safe: ScheduleRule (once, interval, daily, weekly, monthly), scheduleRuleSchema, cronsFor, nextRunAfter, ruleProblem, describeRule, defaultWidgetRule (twice a day around 8 and 18), view types
  schedules/input.ts                 scheduleEditsSchema (what the form sends; never the brief's privacy)
  schedules/permissions.ts           Client-safe: what a run may send or change without asking. narrowPermissions (the form can't add), checkScheduledAction (enforced in app_run_action: confirmed action only, destination forced, stray recipients refused, no repeats, cap per run), cleanFixedArguments
  schedules/model-input.ts           modelScheduleSchema (flat, for tool schemas), ruleFromModel
  schedules/store.ts                 Queries: createScheduleProposal, getOwnedSchedule, listConfirmedSchedules, hasRoomForSchedule, getScheduleOutcomes
  schedules/sync.ts                  Keeps Jobs in step: replaceJobSchedules (a rule can need several cron lines), switchJobSchedules (pause/resume), deleteJobSchedules
  schedules/service.ts               confirmSchedule, declineSchedule, editSchedule, setScheduleEnabled, deleteSchedule, claimScheduleRun, runScheduledTask, startScheduleRun, fireScheduleFromJobs, getSchedulingView
  widgets/spec.ts                    Client-safe: design + data types (data only, no markup or remote images), curated keys, WIDGET_FORMS (26) + FORM_FAMILY (offered designs must differ in family), items' value/delta/status/done/trend/logo, goals[], formFits (what the data can fill; a chart needs 3+ real points), resolveWidgetForm (saved form, or fallback; reads old layouts as a hint), FORM_FIELDS, cleanWidgetData, mergeWidgetData
  widgets/themes.tsx                 Client-safe: theme classes (contrast checked), widgetSkin(style, theme; styles incl. clean), chipClasses, deltaPillClass, icon map, part swatches (validated palette). Add themes/styles/icons in spec.ts and here
  widgets/store.ts                   Queries: listWidgets, createWidgetProposal, activateWidget, setWidgetSize, saveWidgetLayouts, setWidgetCustomization, duplicateWidgetRow, setDashboardAppearance, deleteWidgetRow, writeWidgetData, getWidgetRuns, getProposalOutcomes
  widgets/layout.ts                  Client-safe: 12-col grid constants, SIZE_BOX/BOX_PRESETS, sizeForBox (box → small/medium/large forms), boxSchema, placeWidgets (no overlaps; locked first; unplaced take the first free spot), findFreeSpot
  widgets/appearance.ts              Client-safe: user restyling (zod, every field defaulted): background theme|solid|gradient|image(https), ink auto-contrast, radius, shadow, border, padding, fonts/scale, title style, header toggles; dashboard appearance (background, pattern, compact); widgetFrameStyle
  widgets/edit.ts                    applyWidgetEdit: changes only the fields an accepted edit set out to change, redoes the schedule if it changed
  widgets/edit-request.ts            Client-safe: widgetEditMessage, dashboard → chat handoff in sessionStorage (never the URL, so a link can't send a message)
  widgets/refresh.ts                 Scheduled updates: register/removeWidgetSchedule, changeWidgetSchedule, claimWidgetUpdate, runWidgetUpdate, startWidgetUpdate, catchUpWidgets (overdue on view). Without Jobs runs via after()
  agent-options.ts                   AGENT_AVATARS (+ limits, key guard); agent colors reuse DASHBOARD_COLORS
  chat-files.ts                      PDF and txt/md/csv attachments: size checks, decode for this turn only. Names stay in the database
  agent-runtime/                     Server-only except protocol.ts
    run.ts                           streamAgentReply(agent, messages, signal, {mode,useBrowser,source}): streams text/tool events; always closes the browser; records usage in finally; tracing off
    limits.ts                        getRunLimits(chat|background): maxTurns, browser steps, working time, session length
    wrap-up.ts                       writeWrapUp: final no-tools answer from a plain transcript when maxTurns runs out; saveWidgetDataFromRun: one more turn to save a widget update that ended without saving
    work-log.ts                      createWorkLog: public tool results sent back with the history, so a reply resuming after a card doesn't redo work; never holds private data
    browser/lease.ts                 openSession/closeSession (one session per agent context, DB lease), signed-in hosts, sign out
    browser/run.ts                   createBrowserRun (opens on first step, serial steps, close), createBrowserGuard (private-data limits)
    browser/stagehand.ts             connectStagehand, OpenRouter browser model (chat completions), strict-schema middleware (required for act() on OpenAI)
    browser/hosts.ts                 registrableHost, hostsMentionedIn
    model.ts                         resolveAgentModel (OpenRouter Responses), getOpenRouterClient, getOpenRouterModel, OPENROUTER_BASE_URL, BUILTIN_MODEL_LABEL
    instructions.ts                  buildAgentInstructions: core rules + name/date + available tools + owner's instructions
    apps/mcp.ts                      createAppsMcp(userId): Composio session over MCP, opened on first use; only search + execute are called; readActionOutcome
    apps/action-policy.ts            isReadOnlyAction: by name ("post" right after a read verb is a noun), anything unclear counts as a change and needs approval
    apps/approval.ts                 sealApproval/openApproval (encrypted, 30 min, bound to user + agent), describeArguments
    tools/index.ts                   createAgentToolset(context, options) per run, describeToolCall. Add integrations here
    tools/apps.ts                    check_app_connection (shows Connect card), app_find_actions, app_run_action (reads run; changes go to an approval card)
    tools/show-result.ts             show_result: model-built result card (list, fields, table, text) as data only
    tools/widgets.ts                 offer_widget (call before the answer, since text ends a turn), propose_widget_designs (2 to 4, each its own form and style; refuses repeats of the user's other widgets unless the data leaves no choice), propose_widget_edit (card; only Apply changes it), update_widget_data (chat: merges fields); createWidgetUpdateTool (background: bound to one widget)
    tools/browser.ts                 browser_open, _act, _read_page, _scroll, _extract, _find_actions, _request_login
    tools/background-task.ts         start_background_task (chat runs, when jobs are available)
    tools/schedules.ts               propose_schedule: form card for a new task, a replacement, or a widget's update times; only the user's Confirm acts on it
    tools/web-search.ts              web_search: OpenRouter's openrouter:web_search server tool, wrapped as a function tool
    tools/read-webpage.ts            read_webpage: public pages only (all envs), GET, standard ports, size/time limits, redirects re-checked
    tools/calculator.ts              calculator: own parser, no eval. tools/current-time.ts: current_time (IANA zones)
    tools/budget.ts                  Per-run limits on searches, pages, browser steps and working time (values in limits.ts)
    secrets.ts                       encryptSecret/decryptSecret (AES-256-GCM, AGENT_SECRETS_KEY)
    endpoint.ts                      assertPublicHost, publicOnlyFetch (checks addresses at connect time); normalizeBaseUrl/assertPublicEndpoint/guardedFetch now unused
    errors.ts                        AgentRunError, describeRunError (user-safe messages; never forwards provider error text)
    protocol.ts                      AgentChatMessage, AgentStreamEvent, ChatCard, MessagePage, applyRunEvent (shared with the browser)
  utils.ts                           `cn()` (clsx + tailwind-merge)
  highlighter.tsx                    Shiki core highlighter: loadHighlighter(lang), highlightCode(code, lang)
hooks/
  use-mobile.ts                      useIsMobile() (<768px)
  use-highlighted-code.ts            useHighlightedCode(value, lang) — streaming-aware shiki highlighting
  use-rca-stream.ts                  useRcaStream({assets}): fetches /api/rca/stream-token, opens the WebSocket, reconnects with backoff (1 s → 30 s) and a fresh token, batches updates; a `lagged` notice reconnects (fresh hello; immediately the first time, then backing off 1 s → 30 s while notices keep coming); `freshnessS` option, `stale` = socket down longer than meta.freshness_s; returns states, lastTags, sourceMode, connected, signedOut, stale
  use-polled-json.ts                 usePolledJson(url, initial, 30 s or a function of the data): polls the BFF (through `getBffJson`) while the tab is visible, keeps old data on failure
  use-source-now.ts                  useSourceNow(serverNow, states, mode?): source-clock "now" in ms (meta.now + wall time, every 5 s, elapsed time is stored with the serverNow it was counted for, so a new meta poll restarts from zero in the same render; jumps to a newer stacker `last_seen`; mode "replay" = polled meta.now as it is, no wall time). Used by the stacker grid, station list, incident table and priority-stop banner, all with `usePlantMeta()`'s meta.now + source_mode
  use-incident-list.ts               useIncidentList(initial, query, subscribe, sourceNow) → `{ incidents, loaded }` (`loaded` = a re-read has worked once): an incident list (banner: open incidents; list page: filtered table) from the server render + `incident` frames applied only when they match the query (a non-matching one is removed); every stream `hello` re-reads the list through the BFF (no-store, out-of-order answers dropped, frames during the read re-applied, failure keeps the list)
components/auth/                     auth-form.tsx (client, useActionState; sign-in), auth-showcase.tsx, change-password-form.tsx (forced + settings)
components/dashboard/                create-dashboard-wizard.tsx (client, 2 steps: details → template),
                                     template-preview.tsx (placeholder wireframes per template),
                                     app-sidebar.tsx (client; collapsible="icon": logo, dashboard switcher, Dashboard nav,
                                     Create AI Agent, agents list/empty state, Settings, user menu),
                                     create-agent-dialog.tsx (client; name, avatar, color, model, instructions),
                                     delete-agent-button.tsx (client; confirm, then delete from the sidebar row, chat bar, and agent panel),
                                     agent-avatar.tsx (<AgentAvatar avatar color>, full-bleed inline SVG character portraits; currentColor tints + fixed ink/gold/pink accents),
                                     agent-chat.tsx (client; top bar with New chat (confirm, clears saved messages) + mobile details slot; saved history with Load more on scroll up, streams replies and tool steps from the chat route, links URLs; composer: attach PDF/text, browser toggle, schedule, send),
                                     agent-config-panel.tsx (sections with dividers: identity, AI model, instructions, browser, schedule history),
                                     agent-config-editors.tsx (client; inline edit of avatar, name, instructions), agent-panel-section.tsx,
                                     cloud-browser-preview.tsx (client; always-visible card: live view or "Computer sleeping…", signed-in sites, sign in/out),
                                     browser-login-dialog.tsx (client; user signs in through interactive live view),
                                     background-tasks.tsx (client; polled task list + result dialog), agent-details-sheet.tsx,
                                     dashboard-header.tsx (sidebar trigger, page/agent title, notifications bell, avatar menu),
                                     user-menu.tsx (UserAvatar, UserMenuContent w/ sign-out), widgets-empty-state.tsx
components/widgets/                  widget-face.tsx (a widget's frame at any size, with the user's appearance; used everywhere), widget-forms.tsx (13 original forms + dispatcher), widget-forms-rich.tsx (13 composed forms: overview, rows, checklist, inbox, headlines, activity, agenda, forecast, rings, dials, meters, donut, digest; add one here and in spec.ts), widget-parts.tsx (BigValue, DeltaPill, Sparkline, StatChip, ItemLead…), widget-art.tsx (20 fixed SVG illustrations), widget-edit-dialog.tsx ("Edit with AI"), widget-chart.tsx (recharts, one series), widget-card.tsx (face + size/update/delete menu),
                                     widget-grid.tsx (dashboard: react-grid-layout drag/corner-resize, saves on stop; stacks under 860px), widget-strip.tsx (above the chat, scrolls sideways, folds), widget-chat-cards.tsx (offer + design picker), use-widgets.ts (polling + changes)
components/widgets/customize/        controls.tsx (sliders, segmented, color + background pickers), widget-customize-drawer.tsx (Layout/Style/Text/Header/Updates tabs,
                                     live draft preview, Duplicate/Lock/Reset), dashboard-customize-drawer.tsx, dashboard-canvas.tsx (background + header + grid)
components/schedules/                schedule-fields.tsx (the form), schedule-card.tsx (chat card), schedule-dialog.tsx (edit a task or widget schedule), scheduling-panel.tsx (Widget Scheduling, Regular Scheduling, History tabs, toggles), api.ts
components/setup/                    setup-screen.tsx (server: wizard, or manual steps when setup can't run), setup-wizard.tsx (client: 1 connect, 2 project + services
                                     + env + tables, 3 API keys, 4 create the first admin, 5 finish)
components/settings/                settings-nav.tsx (Usage, Account, Users for admins), users-table.tsx (rows, role/status badges, row menu, delete confirm), add-user-dialog.tsx (AddUserDialog + ResetPasswordDialog; generated password shown once), usage-view.tsx (stats, breakdown tables, activity), usage-chart.tsx (daily token bars, one series)
components/apps/                     apps-directory.tsx (Apps page UI + details dialog), app-logo.tsx, connect-button.tsx, use-app-connect.ts (popup + polling),
                                     app-connected-notice.tsx
components/dashboard/chat-cards.tsx  AppConnectCard, PastConnectCard, AppApprovalCard, ResultCardView (generative UI in chat)
components/brand/logo.tsx            <Logo href> / <LogoMark> (blue tile, 2×2 board forming an X) / <LogoText> "blyzk" + slogan "the intelligence behind industry", APP_NAME, APP_URL https://blyzk.com
lib/landing/copy.ts                  Landing sentences, hero image path, and landingPlainText() for tests
lib/api/types.ts                     GENERATED by `npm run rca:types` from services/rca-service/openapi.json (do not edit; re-run after the API contract changes)
lib/api/client.ts (+test)           Server-only typed `api(auth, method, path, {params, query, body, timeoutMs})` over the generated `paths`: `ApiResult` = data or `{ok:false,status,code,detail}` (rca-api's one error body); network error, timeout or missing RCA_API_URL = 503 `unreachable`; `expectOk`, `ApiError`, `userMessage(failure)` (form text)
lib/api/auth.ts                      signIn, signOut, fetchSession (user + permissions), changePassword; `AuthUser` (role operator|engineer|admin, permissions for display only)
lib/rca/token.ts (+test)             Server-only mintRcaToken(user): HS256 JWT for rca-api (60 s, iss blyzk, aud rca-api), checked against services/rca-service/tests/fixtures/jwt_vector.json
lib/rca/client.ts                    Server-only rcaFetch + typed getMeta/getAssets/getStacker/getTags/getSeries/getAlarms/getAlarmsPerStacker/getTopAlarms/getIncidents/getIncident/getAnomalies; failures come back as { ok: false, status } (503 when unreachable)
lib/rca/proxy-path.ts (+test)        parseProxyPath(): allowlist + traversal guard for the BFF catch-all; parseDismissPath (only `incidents/<uuid>/dismiss`), checkDismissBody (JSON object, ≤ 2048 bytes), readCapped (byte-capped stream reader), prepareDismiss(request, segments) = everything the route checks before contacting rca-api, in order: 404 path, 403 foreign `Origin` (this site's own URL or its `X-Forwarded-Host`; no Origin passes), 413 declared or streamed size, 415, 400 (the route only adds the session check and the forward)
lib/rca/bff.ts (+test)               Client-safe getBffJson<T>(path, signal?) → { ok: true, data } | { ok: false, status } (no-store; 0 = network error or abort, 502 = not JSON): the one browser read of the BFF, used by use-polled-json, use-incident-list, trends-view and alarm-journal
lib/rca/ranges.ts (+test)            Leaf constants: INCIDENT_HISTORY_HOURS (720 = the 30 days kept), INCIDENT_RANGE_HOURS, JOURNAL_HOURS, rangeLabel(hours) ("24 h", "7 d", "30 d"); copy.ts builds its range labels from them
lib/rca/incidents.ts (+test)         Client-safe incident helpers: types from the generated contract, INCIDENT_STATUS_META (icon keys only; labels = plantCopy.incidents.statuses), formatDuration, bannerIncidents, upsertIncident, reconcileIncidents, IncidentQuery/OPEN_INCIDENTS_QUERY/incidentsUrl, matchesIncidentFilter, applyIncidentFrame, parseIncidentView/incidentsHref (list page URL filter), incidentHref(id), INCIDENT_RANGE_HOURS/INCIDENT_HISTORY_HOURS (re-exported from ranges.ts), DISMISS_REASON_MAX/dismissReasonLength/dismissOutcome (dismiss dialog), sourceNowMs (wall clock when nothing is readable), sourceNowForMode, elapsedFor, showIncidentsLoadError, isDetectionPaused (wall clock!), isUuid
lib/rca/meta.ts (+test)              metaPollIntervalMs(mode): 5 s in replay, 30 s in live
lib/rca/search-params.ts (+test)    SearchParam, firstParam (first value of a repeated param), flagParam (?x=1|true), searchHref(path, params, change) (keeps the other params)
lib/rca/timeline.ts (+test)          Pure incident-timeline geometry: STATION_ORDER, layoutTimeline(items, windowStart, windowEnd) → rows (PackML bands on M coloured by the API's `item.status`, same-status neighbours merged, runs narrower than 1/1000 of the window = one "flapping" band; marks; spans, open ones end at source now; x = 0..1 clamped) + ticks (2/5 min, then 10/30/60/120 for ≤ 12 ticks, keyed by epoch ms) + `list` (accessible entries, flapping runs collapsed); describeItem/describeFlapping/clockTime; packmlStatus = fallback only
lib/rca/journal.ts (+test)           Client-safe alarm journal helpers: JournalQuery, parseJournalParams (`?scope=all&station=&type=&q=&ignored=0&hours=24|168`; unknown values fall back, q trimmed ≤ 100), journalApiParams/journalApiQuery (stacker only for pilot scope, limit 200, `before` passed through as received), alarmKey, compareTimestamps (microsecond-safe), mergeAlarmPages (dedupe by key, newest first), hasOlderAlarms, JOURNAL_PATH
lib/rca/live-refresh.ts (+test)      createThrottle (leading + trailing, injectable timers), createIncidentRefresh(id, refresh): refresh on an `incident` frame for this id and on every `hello` after the first, at most every 5 s; `pause()`/`resume()` hold it back (one refresh for what was missed); createPauseGate + `incidentPageGate` (the dismiss dialog holds it while open, IncidentLiveRefresh obeys it)
lib/rca/status.ts (+test)            Client-safe status helpers: status labels/tokens (STATUS_META incl. `fillClass` for SVG), freshness, formatUtcTime (`{ seconds: true }` adds seconds), utcClock, replayLabel
lib/rca/copy.ts (+test)              All plant UI strings (English), incl. trends, nav, banner, detection, incidents; `stackerNumber`/`stackerLabel` ("07"/"Stacker 07"), `stopSummary`
lib/rca/stream.ts (+test)            Client-safe stream types + pure reducers: applyStreamMessage, parseStreamMessage, streamUrl, tagKey (`asset_path|tag`), streamHealth, isStreamStale, laggedReconnectDelayMs (0 for the first `lagged`, then 1 s … 30 s while they keep coming), displayStates (stale → every tile "No data")
lib/rca/trends.ts (+test)            Pure trends helpers: range, selection (URL), live points, merge, window bounds; TRENDS_PATH; trendsQuery takes optional `from`/`to` (fixed window, no `range`); parseFixedWindow (ISO with zone, from < to, ≤ 7 days, strings unchanged), anomalyBandsFor (selected keys, open ones end at the source-clock window end, clamped), anomalyParams/anomalyQuery (fixed start/end, else hours covering the range; limit 1000), upsertAnomaly, pruneAnomalies (live frames that ended before the window start), bandsSummary, liveWindowEnd, stackerOf
app/api/rca/[...path]/route.ts       BFF to rca-api /v1/*: GET for meta, assets, tags, series, alarms, stops, incidents, anomalies; POST only `incidents/<uuid>/dismiss` (JSON ≤ 2 KB, read with a byte cap; a foreign `Origin` → 403; writes the twin DB only); PUT/PATCH/DELETE 405; session required, token minted per request, no cookies forwarded
app/api/rca/stream-token/route.ts    GET → { token, url: RCA_WS_PUBLIC_URL }, no-store; the browser opens the WebSocket itself
components/plant/                    status-icon, stream-status (connected / reconnecting / signed-out, icon + text; used on every plant page), source-badge (Live / Replay), readonly-badge, plant-unavailable (rca-api down or 401), stacker-grid (client: 8x4 tiles from initial states + useRcaStream, only pilot stackers link; "5 s ago" on the provider's source clock), alarms-per-stacker + top-alarms (client: server data, then BFF polling every 30 s while visible via hooks/use-polled-json.ts), station-list (client: stacker state + stations/tags live from the stream; needs PlantMetaProvider for "Last seen"), trends-view (client container: selection, range, series via the BFF, live points batched every 250 ms, URL kept with history.replaceState; anomaly bands from the server render, re-read through the BFF on a range change / "Try again" / every stream `hello` after the first, plus `anomaly` frames upserted by id; bands are coloured and labelled per series; with a fixed incident window: no stream, no range buttons, "Fixed window … / Back to live"), trend-chart (client: recharts lines + Brush + ReferenceArea bands; props in, no fetching; freezes while zoomed), tag-picker (client: cmdk list by station, max 10), plant-meta-provider (client: `<PlantMetaProvider initial renderedAt={Date.now()}>` = the page's one /api/rca/meta poll, 5 s replay / 30 s live; `usePlantMeta()`; wrap everything that reads the source clock or the heartbeat in it: banner, notice, grid, station list, incident table), priority-stop-banner (client: always mounted on the overview; open incidents + stream `incident` frames, re-read after every stream gap, one destructive Alert per running stop, duration on the source clock; only the title is `role="alert"`; after a failed server read (`initialFailed`) it shows "Couldn't load incidents." until the first re-read works; the link has the stacker as sr-only prefix), detection-notice (client, reads the provider: "Detection paused" when `detect_last_seen` is older than 5 min of WALL time; also exports `NoticeAlert`), incident-status-badge (Open/Resolved/Dismissed: icon from INCIDENT_STATUS_META, text from copy), recent-incidents (server: a stacker's last five incidents, under Suspense with a skeleton), filter-links (server: a row of links that each set one URL filter, current one `aria-current`), incident-table (client: the list page's table, live via useIncidentList; start time = the row's stretched link; needs PlantMetaProvider), incident-timeline (server SVG: one row per station, `<title>` on every shape, `<details>` list = accessible equivalent, toggle links via FilterLinks), incident-stops-table, incident-anomalies (links to trends with the incident window), alarm-journal (client: the journal table, a focusable `role="region"` (labelled, `tabIndex=-1`, where focus goes when "Load older" disappears), from the server-rendered first page + "Load older" through the BFF; cursor = last row's timestamp as received, one request at a time, stale answers dropped; an ignored alarm has an "Ignored" badge (reason in its `title`) and the reason as visible text under the alarm text; a 401 shows the signed-out copy), incident-live-refresh (client: `router.refresh()` throttled, shows StreamStatus; holds still while `incidentPageGate` is paused), dismiss-incident-dialog (client: Dialog + Textarea, POST the BFF dismiss route; pauses the live refresh while open; 200 close+refresh+focus the "Dismissed by" note, 409 message, and on close refresh + focus the note), dismissed-note (client: the focusable "Dismissed by" line), source-badge also exports IncidentSourceBadge (Replay)
app/dashboard/(workspace)/plant/page.tsx, plant/stackers/[stacker]/page.tsx  Plant overview (/dashboard/plant) and stacker page (404 unless in meta.rca_stackers); plant/incidents/page.tsx = /dashboard/plant/incidents?status=open|resolved|dismissed&stacker=&hours=24|168|720 (invalid values fall back: any status, pilot stacker, 168 h); plant/incidents/[id]/page.tsx = one incident (404 for a non-uuid or unknown id, shown by `not-found.tsx` next to it; `?show_ignored=1&show_info=1`); plant/alarms/page.tsx = /dashboard/plant/alarms?scope=pilot|all&station=&type=&q=&ignored=0&hours=24|168 (GET form, works without a query; "Show ignored" is a Checkbox + hidden `ignored=0`); plant/trends/page.tsx = /dashboard/plant/trends?asset=&tags=<asset_path|tag,...>&range=15m|1h|6h, or &from=&to= (an incident window: ISO with zone, ≤ 7 days, replaces range; invalid → live view) (404 outside RCA scope; a failed anomaly read shows a note, never PlantUnavailable; lib/rca/trends.ts (+test) = pure helpers); sidebar group "Plant" (Overview, Incidents, Alarm journal, Live trends; only when RCA_API_URL is set, passed from the workspace layout as `plantEnabled`) + header title
components/ui/                       shadcn components (do not bulk-read):
  accordion alert alert-dialog aspect-ratio attachment avatar badge breadcrumb bubble button
  button-group calendar card carousel chart checkbox code-block collapsible combobox command
  context-menu dialog direction drawer dropdown-menu empty field hover-card input input-group
  input-otp item kbd label marker menubar message message-scroller native-select navigation-menu
  pagination popover progress questionnaire radio-group resizable scroll-area select separator
  sheet sidebar skeleton slider spinner switch table tabs textarea toast toggle toggle-group
  tooltip trace
  (AI/chat-oriented: attachment, bubble, message, message-scroller, code-block, marker,
   questionnaire, trace)
README.md, PROJECT_SETUP.md            Overview + quick start; full setup guide (wizard, manual, env vars, deploy, troubleshooting)
docs/superpowers/specs/2026-12-04-landing-knowledge-twin-design.md  Landing rewrite spec (approved). Page not changed until the plan is executed
docs/superpowers/plans/2026-12-04-landing-knowledge-twin.md  Implementation plan for that landing rewrite
docs/superpowers/specs/2026-12-08-fastapi-data-access-design.md  "FastAPI as the only database client" design (approved): one DB credential `blyzk_api`, roles operator/engineer/admin and a permissions table, local job runner, one camelCase API naming style
docs/superpowers/plans/2026-12-08-fastapi-data-access.md  Its implementation plan (20 tasks; runs after Phase 2, before Phase 5). Task 17 also carries the deferred Phase 2 items: stream-token audience, server wall time for "Detection paused", shared stream provider
docs/rca/PLAN.md                     Knowledge Twin RCA pilot design (stacker 7, Cybus MQTT, rca-service FastAPI, phases 1–6). Approved 2026-12-07
docs/rca/phase-1-plan.md             Phase 1 implementation plan (16 tasks: ingest, replay, OPC UA client, API, overview, trends)
docs/rca/phase-1-report.md           Phase 1 report: what changed, how to run, test counts, end-to-end facts, open decisions, limitations
docs/rca/phase-2-design.md, phase-2-plan.md  Phase 2 design (stops, incidents, anomalies, retention) and its 18-task plan (executed)
docs/rca/phase-2-report.md           Phase 2 report: what changed, how to run, acceptance on the 19 Nov replay, recompute identity, open decisions, pending browser checks, limitations
nov 19 all signals/                  2026-11-19-shopfloor-signals.md (data notes) + the 5.4 GB MAA CSV (git-ignored via *.csv)
PROMPTS.md                           Numbered build prompts (34 steps, rebuilt from the Progress Log) with what each builds
docker-compose.yml                   Dev stack: db (TimescaleDB, volume blyzk-db), mosquitto, migrate (Alembic), rca-api, ingest-mqtt, rca-detect (only writer of stops/incidents/anomalies; `RETENTION_DAYS` = 30 applied hourly on the source clock), replay/opcua profiles. One env file per container (secrets split)
infra/db/                            10-init.sh (first start: calls apply-roles.sh), apply-roles.sh (validates passwords, runs roles.sql and grants.sql; also the way to adopt `blyzk_api` on an existing volume), roles.sql (blyzk_owner, blyzk_api), grants.sql (extensions, schemas public/twin, privileges, retires twin_app/blyzk_app); the integration tests reuse both SQL files
infra/env/*.env.example              db.env, mosquitto.env, migrate.env, api.env (BLYZK_API_PASSWORD), ingest.env (MQTT_*), collector.env (OPCUA_*), replay.env (REPLAY_BROKER_*): copy to *.env (git-ignored), one per container. services/rca-service/.env holds only non-secret settings, RCA_SHARED_SECRET and BUS_* (rca-api never sees source credentials)
services/rca-service/alembic/        env.py (MIGRATION_DATABASE_URL, version table in public), two independent branches: `twin` = 0001_timeseries (twin schema, hypertables, needs TimescaleDB) then 0003_chunk_interval (1-day chunks), then 0004_incidents (twin.stops/incidents/anomalies, drops the Timescale retention policies, `twin.drop_raw_chunks()` for rca-detect's retention), `app` = 0002_app_schema (public app tables, plain Postgres). Use `upgrade heads` (both), `app@head` or `twin@head`; plain `head` fails
services/rca-service/                Python project (uv). Read-only twin backend; never writes to the plant. README.md = setup, env vars, replay, real broker, OPC UA, tests
  config/stacker.yaml                Stacker type template: tag aliases, stations, PackML state map, scopes, alarm_ignore, stop_min_s (30), incident_merge_s (120), anomaly defaults. config/opcua-nodes.sim.yaml = node map for the simulator
  src/rca/core/                      settings (env), logging, models (events), template, clock (source clock: wall in live, latest event in replay; `trusted_time` = 300-s skew limit for tag points, `trusted_alarm_time`/`ALARM_LATE_MAX_S` = alarms keep their own time up to 20 min late; the shared constants `MAX_SKEW` 300 s, `ALARM_LATE_MAX` 1200 s, `ALARM_LOOKBACK` 120 s, `LATE_ALARM_REACH` 1500 s, `LATE_ALARM_WINDOW` 1620 s), template (`incident_merge_s` must stay below `LATE_ALARM_WINDOW`; ignore patterns compile with IGNORECASE | DOTALL), local_only (the bus and replay publish only to mosquitto/localhost/127.0.0.1/::1 unless TWIN_ALLOW_NONLOCAL_BUS=1 in the process env), auth (HS256 JWT; `python -m rca.core.auth dev-token`), db (async engine)
  src/rca/connectors/                maa.py (MAA envelope parser: alias dedup, scope, timestamp rule), mqtt.py (read-only source), replay.py (`prepare` CSV → Parquet, `play` into the dev broker; refuses the live broker), opcua.py (read-only: browse/read/subscribe)
  src/rca/domains/auth/              Auth domain (four files): sign-in (scrypt in a thread, atomic 5-failure lock for 15 min, dummy-hash verify for unknown emails), sessions (token hash in `sessions.id`, slides when < 3.5 days left), change-password (revokes other sessions), `AuthPrincipalSource` (session and run bearers; run needs an active user; DB role `member` reads as `operator` until Task 5)
  src/rca/core/lock.py               WriterLock: Postgres advisory lock `DETECT_LOCK_KEY` (0x52434144), one rca-detect or recompute at a time (+ InMemoryWriterLock)
  src/rca/ingest/                    store.py (protocol, `MICROSECOND` = the one 1-µs constant, `StateTags.point_key` = the one order of tag points at the same time, `ordered_events`; `alarms(..., oldest_first=)`, `points(..., limit=None)`, `latest_point_before(prefix, tag, before, lookback)` with the caller passing RETENTION_DAYS), timescale.py + memory.py (stores: iter_events, points, modes, drop_raw_before), bus.py (internal MQTT bus + BusMessage topics: tags, alarms, modes, incidents, anomalies, heartbeat), hub.py (WebSocket fan-out, per-client queue drop-oldest)
  src/rca/ingest/derived*.py         DerivedStore protocol (stops, incidents, anomalies; upserts keep dismissals, and a stop upsert without an `incident_id` keeps the stored link; `anomalies(..., oldest_first=)`; `stops()` = stops that started in the window), derived_memory.py, derived_timescale.py: written only by rca-detect
  src/rca/detect/                    state.py (PackML option-A state tracker; `as_int` shared with the timeline), stops.py (StopDetector: alarms attach by their own timestamp, distinct activations, late window 27 min; `take_released()` hands out a stop once that window has passed), incidents.py (IncidentBuilder, merge 120 s, titles; decides on the stacker's own clock; `release(stop_id)` forgets a group when all its stops are released), anomaly.py (RollingZScore, Ewma = level-shift detector with re-baseline, Threshold, AnomalyEngine), pipeline.py (DetectPipeline: dedupe, tie order `StateTags.point_key`, per-stacker data clock with `STACKER_STEP_CAP`/`STACKER_JITTER` 30 s, emit window, `scoped_time`, tick then release), timeline.py (build_timeline for the incident page)
  src/rca/api/                       app.py, deps.py, schemas.py, windows.py (Hours, JournalHours, fixed `start`/`end` windows), export_openapi.py; routers: health, meta (incl. detect_last_seen), assets, tags, series, alarms (journal, ignore list), stops, incidents (list, detail with timeline and `truncated`, POST dismiss = rca-api's only write), anomalies (hours or fixed start/end), stream (WS /v1/stream)
  src/rca/workers/                   ingest_mqtt.py, collector_opcua.py, bus_consumer.py, runtime.py (shared retry/supervision/stats/entrypoint, and the shared shutdown: `shut_down`, `QUEUE_END`, `DRAIN_TIMEOUT_S`, `WRITE_TIMEOUT_S`; `WRITE_RETRY_DELAYS_S` = 3 retries), detect.py (rca-detect: advisory lock, catch-up, live follow, 5 s tick that pauses while the bus is down or a gap heal is pending, heartbeat 30 s, hourly retention; `recompute` CLI), detect_replay.py (catch-up / recompute reader; `PRE_ROLL` 2 h, `EMIT_LEAD` 10 min, `LATE_REVISION_REACH` 1740 s)
  alembic/                           see below. openapi.json = exported contract (committed)
  tests/                             unit (no Docker) + integration (marked `integration`: TimescaleDB, Mosquitto, OPC UA simulator); fixtures are hand-made JSONL plus Python builders: `tests/fixtures/builders.py` (one epoch `T0` = 2026-11-19 12:00 UTC and `at(s)`; `asset`, `point`, `point_on`, `batch`, `alarm`, `mode`, `packml`, `incident`, `anomaly`, `scripted_fault`), `derived_rows.py`, `jwt_vector.json`. Pinning the tests to a fixed epoch keeps them off the wall clock: never start a retention job with a wall-clock "now" on that data
infra/mosquitto/, infra/opcua-sim/   Dev broker config + entrypoint (login from env); IndustriAgents OPC UA simulator image
THIRD_PARTY_NOTICES.md               Licences and attribution of the open-source projects and container images the twin uses or follows
scripts/dev-replay.ps1               Windows: copies env examples, refuses REPLACE_ME, `docker compose up` + replay at -Speed (default 10)
components.json                      shadcn config (aliases @/components, @/lib, @/hooks, @/components/ui)
next.config.ts                       reactStrictMode; serverExternalPackages: stagehand
```

## Conventions
- Server Components by default; add `"use client"` only where hooks/events are needed.
- Style with Tailwind classes + `cn()`; use theme tokens (`bg-background`, `text-muted-foreground`…), not inline styles.
- Add shadcn components with `npx shadcn@latest add <name>` (do not hand-write them).
- DB access only via `import { db } from "@/db"`; schema changes → edit `db/schema.ts` and add an Alembic migration in `services/rca-service/alembic/versions/`, then `npm run db:migrate`. Never run `alembic` destructively against a live database; adopt a drizzle-created one with `alembic stamp app@head` (never 0001 on a non-Timescale DB; PROJECT_SETUP.md). New migrations extend one branch: `alembic revision --head app@head` or `twin@head`.
- DB: Alembic is the only migration tool; Drizzle is a query library for `public` until the follow-up plan "Data access moves to FastAPI" (then only FastAPI talks to the database; `blyzk_api` is already the only backend login). Reset the twin with `make reset-twin` / TRUNCATE of the `twin` tables (stop rca-detect and rca-api first, then start them again: they keep state in memory and rca-detect would write into the empty tables), never `docker compose down -v` (it deletes the app data).
- Plant: no write path to the plant, ever (no OPC UA write/call, no MQTT publish to the source broker). Times are UTC; "now" is the source clock. UI copy lives in `lib/rca/copy.ts`; rca URLs are server-side env, never `NEXT_PUBLIC_`.

## Known Issues / TODO
- [ ] Create the first admin on each installation: `npm run create-admin` (or the setup wizard). No public sign-up; no password-reset email (an admin resets it in Settings → Users).
- [ ] The old CloudHike Auth service and its keys are in git history: rotate the database password and Jobs key, delete the project's Auth service in the CloudHike dashboard, and delete the orphaned Jobs schedule 59251432-6a35-44c5-8755-abc736f1bd9a.
- [ ] No ThemeProvider yet (dark tokens exist, no toggle).
- [ ] `npm run lint` broken: `next lint` removed in Next 16 → switch script to `eslint .`.
- [ ] UI-only (no handlers yet): Settings, Profile.
- [ ] Chat UI isn't verified in a browser yet; runtime and tools tested directly against OpenAI and a fake provider.
- [ ] Chat: PDF and plain text (.txt, .md, .csv) are sent with the current message only (up to 5 files, 2 MB each, 2.5 MB together). Names stay in the database, so a later message no longer has the file. Other types are refused. No Markdown rendering (agents are told to write plain text).
- [ ] Scheduled runs only report unless the user confirmed an action on the form. App actions are enforced on the server (schedules/permissions.ts), with destinations recognized by field name, so a destination field with an unusual name isn't caught unless it's fixed. A message's content is still the model's, and page text can influence it. Browser actions (`permissions.browser`) are only instructions to the model, because browser_act can't be limited: same gap as below. Send actions were tested with the real model against a fake Composio, since the key here is `ck_`. On localhost a due sending task can fire late, whenever the page is next open.
- [ ] A schedule's result reaches the open chat only on reload (the History tab shows it live).
- [ ] Schedules not yet seen firing from Jobs at a deployed URL. Tested: the live Jobs API (create, pause, resume, edit, delete), signed deliveries to local routes, real model and Browserbase runs, and the panel and form in Chrome with a mocked API. The agent page wasn't driven signed in.
- [ ] Accepted edit proposals stay as `applied` rows, each with a copy of the data, until their widget is deleted, so a card can keep showing it was applied.
- [ ] Each widget update and scheduled task is an agent run until it's paused or deleted (24 widgets and 20 scheduled tasks per agent are the only caps). Twice-a-day widgets by default make this bigger. Jobs also caps a project at 50 schedules (a rule with times on different minutes uses more than one) and 5-minute runs; past 50, widgets only update when viewed and a new task's Confirm is refused.
- [ ] Without JOBS_TARGET_URL on localhost there are no cron schedules: widgets and tasks run when the panel or dashboard is open and they're due, or via Update now / Run now. Set it to a public URL (a tunnel works) to test real firing.
- [ ] Widget flow tested against the built-in OpenAI model only, and the UI with a mocked API; not yet with a connected provider, a private-data app, or a live cron firing at a deployed URL.
- [ ] Every agent run spends the platform's OpenRouter key. Usage is recorded; there is no plan or monthly token cap.
- [ ] OpenRouter path (agents, search, browser) isn't verified live yet.
- [ ] Browser guard gap: after a signed-in site, search/read tools turn off and browser_open is limited, but a click or form on a hostile page
      (browser_act) can still send data elsewhere. Consider an approval step for act on signed-in sites. New private-data tools must use the guard.
- [ ] Each browser session gets a new IP (same city and network), so sites that tie a login to one IP can still ask again. Only a fixed external proxy would fix that. `signedInHosts` also lists sites merely opened in the sign-in dialog, not confirmed logins.
- [ ] No per-user limits on Browserbase time either. Live view and sign-in dialogs aren't verified in a real browser yet.
- [ ] Stagehand 3.7.3 asks for Node ≥20.19 (local is 20.18; tested working). Long routes need a host that allows 10 to 60 minute requests.
- [ ] PENDING DB CLEANUP (CloudHike database): schema dropped `ai_connections`, `ai_usage.billed_to/provider` and `agents.provider/model_*`, but that DB still has them
      (needs a confirmed manual `ALTER TABLE`/`DROP`, never a blind push; drizzle-kit is gone). billed_to/provider were made nullable (2026-11-09) so usage saves again. Adopt it with `alembic stamp app@head` only after comparing the tables with migration 0002.
- [ ] Setup wizard's "create tables" step (`alembic upgrade app@head`) was not run against live CloudHike yet; it needs `uv` on the PATH of `npm run dev`. The twin branch (0001) is never run on plain Postgres.
- [ ] Bring-your-own AI was removed: plan logins (Claude Pro/Max, Cursor) can't be used by third-party apps, and ChatGPT's official
      "Sign in with ChatGPT" needs OpenAI approval for hosted apps. Revisit if OpenAI grants a client ID.
- [ ] Usage: browser model tokens are counted but not requests. Days are UTC. The report does not block runs.
- [ ] `COMPOSIO_API_KEY` in .env.local is a `ck_` consumer key, so Apps show "not set up". Needs a project key (`ak_`). The flow was tested against a local fake MCP server, not yet against live Composio sessions or a real app sign-in.
- [ ] Private-data guard resets each message: data read in an earlier reply is back in the history while web tools are on again, now for as long as it stays in the latest 50 messages. Same for the browser. Replies now record `touchedPrivateData`, which widgets use; the general fix can use it too.
- [ ] Saved conversations hold app data shown in result cards and approval fields in plain text (New chat deletes them). A run also still stops when the tab closes (its work so far is saved).
- [ ] No per-user limit on Composio usage either.
- [ ] X/Twitter, TikTok and Threads have no Composio-managed sign-in, so they'd need our own developer app + auth config in Composio. Instagram works only for Business/Creator accounts; Facebook is Pages only.
- [ ] First-time setup: BUNDLED_CONNECT_APP in lib/setup/cloudhike-api.ts is empty, so one-click "Connect CloudHike.dev" is hidden and setup asks
      for a workspace API key until a developer app is registered (callback http://localhost:3000/api/setup/cloudhike/callback). A client secret
      shipped in the source is public to anyone with the code. Tested in Chrome on a copy with no env files: setup screen, guards, bad key, key
      validation and .env.local writes. Not yet run against live CloudHike (no workspace key here): OAuth, create/deploy/poll/env and db push.
      The v1 project-status response shape is assumed to match MCP get_project (`services[]`).
- [ ] Not committed to git yet (everything untracked).
- [ ] The current Vercel deployment still has the plan page. `users.plan` was dropped with `ALTER TABLE`, so that deployment fails when a signed-in page reads the column until this build is shipped.
- [ ] Dashboard drag/resize and the Customize drawers aren't verified in a real browser yet (types, Tailwind output, layout logic and routes checked). Image backgrounds load from whatever https host the user pastes; no upload yet.
- [ ] The 4 customization columns were added with direct `ALTER TABLE … ADD COLUMN IF NOT EXISTS` (not a schema push, which would also drop the pending legacy columns).

- [ ] Plant pages (/dashboard/plant, stackers/7, trends, incidents, incidents/[id], alarms) are checked headless only (HTML, curl, tests), not in a real browser: live socket and stream frames, tooltips, dialogs and focus, Brush zoom, dark mode, 390 px, keyboard. Lists in docs/rca/phase-1-report.md and phase-2-report.md.
- [ ] Phase 2 open decisions (docs/rca/phase-2-report.md): alarm ignore-list review by a PowerCo engineer, anomaly defaults and whether the z-score and EWMA anomalies of one drift are merged per tag, dismiss has no roles until Phase 5. Known: a quiet stacker's incident comes about 60 s after its last point (own clock + 30-s jitter allowance); `write_retry` warnings (a 10-s DB write timeout, retried at once and never dropped; 11 in the last replay, none in the first; cause unknown) in two of three replays. Also open (report, "Open decisions" 6 and 7): the Docker volumes lost on 2026-12-08 ~10:08 (external cleanup per Docker events; replay and dev admin rebuilt) and whether a re-report of an alarm older than 1200 s should be dropped instead of getting gateway time.
- [ ] Phase 2 known limitations (report, "Known limitations"): the incident detail reads alarms/anomalies oldest first and flags `truncated`, so a very long open incident loses its newest ones (and hidden info/ignored alarms count against the 5000 cap); `/v1/stops` lists stops that started in the window; recompute assumes no dismissals while it runs; the ticker pauses while the bus is down; a TLS proxy in front of Next.js must pass `X-Forwarded-Proto`/`-Host` or the dismiss `Origin` check answers 403; the fix wave's web changes and the `truncated` note are not browser-checked (rca-api must be rebuilt for the flag).
- [ ] The repo root `.env` `DATABASE_URL` points at CloudHike, not the local compose database (`blyzk_api` on 127.0.0.1:5432; set it to `postgresql://blyzk_api:<BLYZK_API_PASSWORD from infra/env/api.env>@127.0.0.1:5432/blyzk`); the plant page checks override it in the process. The data-access plan makes this moot (Task 19 deletes `DATABASE_URL`).
- [ ] Trend chart palette is all blue (the theme's five `--chart-*` tokens); series 6-10 are dashed. One Y axis for all tags.
- [ ] PackML Stopped (2) with Manual mode (3) shows as Suspended (mode rule wins); stacker 7 sits in that state in the replay. Pending review by a PowerCo engineer.
- [ ] Role `member` still exists; it goes away with the roles migration in Phase 5. rca-api accepts it today.
- [ ] Next.js still reads `public` through Drizzle, now with the shared login `blyzk_api`; the plan "Data access moves to FastAPI" is written (`docs/superpowers/plans/2026-12-08-fastapi-data-access.md`, 20 tasks, spec in `docs/superpowers/specs/`) and runs after Phase 2, before Phase 5; not started.

## Progress Log
<!-- newest first; one line per change: YYYY-MM-DD — what changed -->
- 2026-11-06 — Project scaffolded (Next 16, Tailwind 4, shadcn base-nova, Drizzle, better-auth). CLAUDE.md created.
- 2026-11-06 — CloudHike Postgres + Auth provisioned; sign-in/sign-up (Google, GitHub, email), /auth/callback,
  protected /dashboard, proxy.ts guard, users synced to public.users. better-auth superseded.
- 2026-11-06 — UI refresh: blue theme tokens, Plus Jakarta Sans + Geist Mono, landing page, split auth layout,
  dashboard shell (sidebar, KPIs, chart, recent runs). Added components/brand, components/dashboard.
- 2026-11-06 — Dashboard stripped to header (user + sign-out) with empty main; removed components/dashboard.
- 2026-11-06 — Onboarding: `dashboards` table, /dashboard/create 2-step wizard (name/icon/color → template),
  /dashboard redirects there until the user has a dashboard. Template previews are placeholders.
- 2026-11-06 — Dashboard shell: `(workspace)` route group layout with collapsible sidebar (dashboard switcher w/
  multi-dashboard support via `active_dashboard` cookie, agents empty state, user menu) + header (bell, avatar);
  /dashboard shows "No widgets added yet" empty state. /dashboard/create now allows additional dashboards.
- 2026-11-08 — Create AI Agent: `agents` table, dialog (name, SVG avatar, color, provider, instructions), sidebar
  lists saved agents and updates in place after creating. Provider choice is stored only; no connections yet.
- 2026-11-08 — Agent avatars redrawn as character portraits (robot, astronaut, sun, cat, bear, bunny, owl, ghost,
  cloud, alien). Stored keys unchanged; only labels and art changed.
- 2026-11-08 — Agent chat page `/dashboard/agents/[agentId]`: chat + composer, config panel (instructions, cloud browser
  preview with large view, schedule history). Sidebar agents link to it. Uses sample data throughout.
- 2026-11-08 — Agent panel: avatar, name and instructions editable inline (`updateAgentAction`); dividers between sections.
- 2026-11-08 — Agent runtime: OpenAI Agents SDK in `lib/agent-runtime`, streaming chat route, built-in OpenAI model, per-agent
  base URL + model + encrypted API key for any OpenAI-compatible API, tool registry for later integrations.
- 2026-11-08 — Default agent tools for all models: web_search, read_webpage, calculator, current_time. Chat shows tool steps and
  clickable links; panel lists tools. Connection-time address checks close the DNS rebinding gap.
- 2026-11-08 — Cloud Browser: Browserbase + Stagehand tools, session per run that opens on first use and always closes, per-agent login context with
  user sign-in through live view, private-data guard, live panel. maxTurns 40 chat / 150 background with wrap-up answer. CloudHike Jobs deployed for background tasks.
- 2026-11-08 — Connected apps via Composio: 20-app catalog, Apps page, per-run MCP session, Connect/approval/result cards in chat. Reads run directly; changes need the user's approval and run from a sealed token. Reading an app trips the private-data guard.
- 2026-11-08 — Agents no longer redo work after Connect/approval/sign-in: `work_log` event carries public tool results into the next run. Agents check the app connection before anything else, then finish the request in one reply.
- 2026-11-08 — Saved browser logins: tested live that a context keeps logins through close, dropped connection and timeout. Agents now get the saved sites list, and browser_request_login is refused for a saved site until the run has opened it. No proxy: a country-level proxy changed city, ISP and timezone every session.
- 2026-11-08 — Chat history: `agent_messages` table, server builds the model's history from it, chat loads the latest 10 and 10 more on scroll up. `agent_approvals` makes each approval single-use and keeps its result across reloads. Task results join the chat. Panel: Tools section removed, browser card always shows ("Computer sleeping…").
- 2026-11-09 — Widgets: agents offer one in chat, show 2 designs with real data, build Small/Medium/Large on pick, add at Medium to the dashboard and a strip above the chat; size switch, delete, Update now. Each widget has a real Jobs cron schedule running a read-only update that only replaces its data, with catch-up on view. Panel's sample Schedule History is now real Scheduled Updates; composer's schedule menu asks for a widget.
- 2026-11-09 — Widget updates: a run that fetched data but didn't save gets one more turn with only the save tool. Updates now merge (a field the source lacks keeps its value) instead of pushing the model to fill every field, which had padded a chart with made-up points. One-point charts are stored and drawn from two points.
- 2026-11-09 — Widget styles and editing: 6 styles (classic, illustrated, pop, glass, neon, editorial), 7 new color themes and 20 colorful SVG illustrations. Agents offer up to 4 designs, each a different style. "Edit with AI" on a widget, or asking in chat, gets a review card from `propose_widget_edit`, and only Apply changes the widget, including its title, data and schedule.
- 2026-11-09 — Scheduling: `agent_schedules` table and `propose_schedule`, a form card in chat with date, time, frequency and timezone; only Confirm creates the Jobs schedule. Widgets moved from `cadence`/`time_of_day` to the same rule (data migrated, existing widgets keep their times) and default to twice a day around 8 AM and 6 PM, with a card after adding one and "Update schedule" in their menu. Panel's Scheduling section has Widget Scheduling, Regular Scheduling and History tabs with pause toggles. Runs record whether they used the browser, wait for a busy agent browser, skip duplicate deliveries, and can refresh a linked widget.
- 2026-11-09 — Scheduled tasks can send or post when asked: the agent lists the exact action on the form, the user confirms it, and each run does only that, to the destination on the form. History shows exactly what each run sent.
- 2026-11-09 — Widget forms: designs now pick one of 13 visual forms (number, trend, bars, heat, gauge, waffle, ranking, split, tiles, feed, podium, timeline, scene) instead of block layouts, each drawn at all three sizes, so sizes.ts and its model call are gone. The data decides which forms are possible, and new designs can't repeat a form and style already on the user's dashboard. Cards dropped the footer, note and subtitle. Existing widgets draw in the closest form to their old layout with no data change.
- 2026-11-09 — Settings: AI Models (connect ChatGPT/Claude/Gemini/Grok/DeepSeek/Kimi/OpenRouter/custom with an API key, checked with one request before saving; one active connection runs all agents, or the built-in model) and Usage (tokens per day by who pays, by model/agent/activity/kind, activity counts). Per-agent model settings removed from the agent panel and Create agent. `ai_connections`, `ai_usage` tables; every run records its tokens.
- 2026-11-09 — Built-in model fixed to gpt-5.4 (`BUILTIN_MODEL_NAME`) for agents, web search and the browser; `OPENAI_DEFAULT_MODEL` and `BROWSER_MODEL` removed.
- 2026-11-09 — Removed bring-your-own AI (API keys, AI Models settings, per-agent model columns): all agents run on the built-in model. Settings now has only Usage, with a single-series daily chart. DB push for the dropped columns is pending.
- 2026-11-09 — Social media apps: LinkedIn, Reddit, Instagram, Facebook, YouTube, Pinterest in a new "Social media" category. Read policy knows "post" as a noun, LOAD and *_DETAILS; scheduled posts can't change subreddit, page, board, account, reply target or audience unless set on the form.
- 2026-11-09 — Dashboard customization: drag widgets anywhere on a 12-column snapping grid and resize from any corner (react-grid-layout; others move aside, optional auto-arrange). Customize drawer per widget (layout, background solid/gradient/image, radius, shadow, border, padding, text color/size/font/title style, header toggles, update schedule) with live preview; Duplicate, Lock, Reset design. Dashboard background/pattern drawer. `widgets.layout/appearance/locked`, `dashboards.appearance` columns.
- 2026-11-09 — Gallery-style widgets: 13 composed forms modeled on app widgets (KPI strip over chart, rows with logos/sparklines/change pills, checklist, inbox chips, news tiles, agent activity, agenda, forecast strip, rings, dials, meters, donut, briefing cards); trend/bars/heat/number/scene gained change pills and stat chips. New `clean` style. Data gained item value/delta/status/done/trend/logo, figure icon and `goals` (all optional, old rows read fine). Designs in one proposal must come from different layout families when the data allows.
- 2026-11-09 — Widget Customize drawer redesigned: the tab bar no longer overflows (Tabs' fixed h-8 overridden), the preview measures the drawer instead of a fixed 392px, the toolbar shows the size name, the lock state shows as a banner on Layout with disabled controls, and the sections in each tab are split by rules. SliderField takes `disabled`.
- 2026-11-09 — Renamed the app XBoard.ai (logo, sidebar, metadata, agent instructions, built-in model label, fetch user agent). New professional landing page with a product mock, app marquee, features bento, steps, templates, safety, FAQ.
- 2026-11-09 — New chat: button in a bar at the top of the agent chat deletes all saved messages with that agent (after a confirm), so the next reply starts with no history. Approval records, widgets, schedules and tasks stay.
- 2026-11-09 — Plans: Free (2 agents, 5 widgets, 500K tokens/month) and Pro ($19: 20 agents, 100 widgets, 10M tokens). `users.plan`; limits enforced on agent create, widget pick/duplicate/proposal and every agent run. Settings → Plan & pricing (meters + pricing table linking to TubeGuruji), sidebar "Upgrade to Pro" for Free users.
- 2026-11-09 — Claude as platform model: `AI_PROVIDER=anthropic` runs agents on claude-opus-5-5 (medium effort, server-side refusal fallbacks) through `AnthropicAgentModel`, and web search on Claude's search tool. OpenAI stays the default; browser stays on OpenAI. `BUILTIN_MODEL_NAME` → `OPENAI_MODEL_NAME`. Added `@anthropic-ai/sdk`.
- 2026-11-09 — First-time setup: an unconfigured copy shows a setup wizard on / (and /setup in dev): connect CloudHike.dev (OAuth developer app or workspace API key), pick or create a project, deploy Postgres/Auth/Jobs, write .env.local, create tables, then enter OpenAI/Anthropic/Browserbase/Composio keys. Dev + localhost only. `db` is now created lazily.
- 2026-11-09 — Docs: README.md, PROJECT_SETUP.md and PROMPTS.md (numbered build prompts reconstructed from this log).
- 2026-11-09 — Removed legacy better-auth (lib/auth.ts, lib/auth-client.ts, app/api/auth, package): fixes the BETTER_AUTH_SECRET warning on deploy.
- 2026-11-09 — Vercel Pro deploy fix: jobs routes maxDuration 3600 → 1800 (Pro limit); JOBS_TIMEOUT_SECONDS clamped to 1800.
- 2026-11-30 — Sign-in and sign-up render per request, so a Vercel build without `AUTH_URL` no longer dies while prerendering `/sign-up`.
- 2026-11-30 — Agents, web search and the cloud browser run through OpenRouter (`OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, default openai/gpt-5.4). Removed direct OpenAI and Anthropic keys and `anthropic-model.ts`.
- 2026-11-30 — Delete an agent from the sidebar, the chat bar and the agent panel. The row cascades; Jobs schedules and the browser context are removed; token usage stays.
- 2026-12-01 — Renamed the product to blyzk. Slogan “the intelligence behind industry” sits under the wordmark. Public domain is blyzk.com.
- 2026-12-04 — Removed Free/Pro billing for B2B: plan page, Upgrade to Pro, TubeGuruji, and agent/widget/token caps. `users.plan` dropped. Usage stays. `/dashboard/settings/plan` redirects to usage.
- 2026-12-04 — Chat attachments: PDFs go to the model as OpenRouter `input_file` data, and .txt/.md/.csv as text, on the current turn only.
- 2026-12-04 — Default OpenRouter model is `anthropic/claude-sonnet-5.5` (agents, web search, cloud browser).
- 2026-12-04 — In-app auth: email + password with admin-managed accounts (roles admin/member, no public sign-up), DB sessions (7-day sliding), forced password change on first sign-in or reset, Settings → Account and Users (add, reset password, role, disable, delete), `npm run create-admin` and a setup-wizard admin step. Disabled users' background work is skipped; deleting a user also removes their Composio connections, browser logins and Jobs schedules. CloudHike Auth, Google and GitHub sign-in removed (`AUTH_*` env vars gone).
- 2026-12-04 — Landing spec only: knowledge-twin copy and a generated hero board. Page not changed yet.
- 2026-12-04 — Landing knowledge-twin spec approved. Implementation plan written. Page not changed yet.
- 2026-12-04 — Hero photograph is a cinematic production line with robots, replacing the product-board image.
- 2026-12-04 — Landing headline highlight is "root cause", so the line reads "Find the root cause on the line".
- 2026-12-04 — Landing page rewritten as a manufacturing knowledge twin (OPC UA, MQTT, asset logs, root cause) with a generated hero board.
- 2026-12-07 — `*.csv` git-ignored; the MAA CSV was taken out of the unpushed commit. RCA pilot design drafted in docs/rca/PLAN.md (no code yet).
- 2026-12-07 — RCA pilot moved from stacker 13 to stacker 7 (most stops, richest signals, repeating failure modes); stops detected from PackML. Phase 1 plan written.
- 2026-12-07 - One database, Alembic only, least-privilege secrets: database `blyzk` (schemas `public` = app tables via migration 0002, `twin` = plant tables), roles `blyzk_owner` / `twin_app` / `blyzk_app`, drizzle-kit and `db:push|generate|studio` removed (`db:migrate` added), one secrets file per container (infra/env), new volume `blyzk-db`.
- 2026-12-07 - Migrations split into independent Alembic branches (`twin` = 0001, needs TimescaleDB; `app` = 0002, plain Postgres): compose `migrate` runs `upgrade heads`, the setup wizard runs `upgrade app@head`, adoption is `stamp app@head`. Docs: twin-only reset (`make reset-twin` / TRUNCATE) instead of `down -v`, which also deletes app data.
- 2026-12-07 - RCA Phase 1 Task 12: typed server-side rca client, HS256 token minting (shared JWT vector), BFF proxy `/api/rca/[...path]` (GET, allowlist) and `/api/rca/stream-token`.
- 2026-12-07 - RCA Phase 1 Task 14: Plant overview (32 stacker tiles, alarms per stacker, top alarms), stacker 7 page with live stations, sidebar "Plant" group, header title. Browser check (live socket, tooltip, dark mode, 390 px) still open.
- 2026-12-07 - RCA Phase 1 Task 15: live multi-tag trends (/dashboard/plant/trends): up to 10 series keyed asset_path|tag, 15 min / 1 h / 6 h on the source clock, Brush zoom, live points from the stream, tag picker, selection in the URL. Browser check still open.

- 2026-12-07 - RCA Phase 1 complete (Task 16): read-only knowledge twin for the stacking area. rca-service (FastAPI, MQTT ingest, CSV replay, read-only OPC UA client, TimescaleDB, PackML state, bus + WebSocket) in Docker Compose, plus the Next.js Plant pages (overview, stacker 7, live trends). Verified: 328 unit + 33 integration Python tests, 72 Node tests, build, headless end-to-end on the 19 Nov replay; report in docs/rca/phase-1-report.md. Follow-up plan 'Data access moves to FastAPI' comes before Phase 2.
- 2026-12-07 - RCA Phase 1 final review fixes: state warm-up retries with backoff and re-warms (merge by timestamp) on every bus reconnect; one bad event no longer restarts the subscription; plant pages show stream status and dim tiles to No data after the socket was down > freshness_s (lagged reconnects); bus/replay publish only to local hosts + wider no-writes tripwire (BusPublisher.send); source credentials split into infra/env/ingest.env, collector.env, replay.env (rca-api sees none); alarm timestamps follow the 300 s skew rule; migration 0003 sets 1-day chunks; ingest write timeout 10 s and a dead critical task exits the container; Plant nav hidden without RCA_API_URL.
- 2026-12-08 - RCA Phase 2 complete (Task 17): stop log, incidents and anomalies written by the new rca-detect worker (advisory lock, catch-up, recompute CLI, 30-day retention on the source clock), priority-stop banner, incident list and timeline with dismiss, alarm journal with ignore list, anomaly bands on trends. 19 Nov replay: 52 stops (33 of 30 s or longer), 10 incidents, 96 anomalies. Verified: 763 unit + 74 integration Python tests, 177 Node tests, build, headless page checks; report in docs/rca/phase-2-report.md.
- 2026-12-08 - RCA Phase 2 Task 18 (live/recompute parity, alarm timing): the first acceptance run showed live and recompute differing (one incident id, two anomaly ids, `alarm_count`, mode at start). Fixed: decisions of a stacker (incidents, staleness) use its own clock (newest tag-point time + the source clock's elapsed time since, less a 30-s jitter allowance, steps capped at 30 s; never another stacker's offset), one order for points with the same timestamp (`StateTags.point_key`), alarms keep their own time up to 20 min late (`trusted_alarm_time`), attach to stops by timestamp for 27 min and revise stop and incident, `alarm_count` counts distinct (number, time), catch-up pre-roll 2 h. 19 Nov replay again: 52/33/10/96, live, recompute and a restart's catch-up byte-identical. 798 unit + 71 integration Python tests.
- 2026-12-08 - RCA Phase 2 final review and fix wave (`9cb05c8..a94efa9`, 23 commits; whole phase `44add8a..e3da287`, with two bugs found in acceptance and fixed: a restart rewrote an incident from a truncated pre-roll stop (P31), and the Windows selector loop lost database rows (P32, `use_windows_selector_loop()`)): a stop revision keeps its incident link; the incident builder forgets an incident only when the stop detector has released its stops (an ended incident is resolved first); catch-up/heal bounds follow the skew rules and the ticker pauses while the bus is down; the incident detail reads oldest first, all PackML points, and flags `truncated`; one `getBffJson`, the overview banner always mounted, dismiss reads a capped body and checks `Origin`; one test builders module; shared worker shutdown in `workers/runtime.py`. `RETENTION_DAYS` is 30 (set by the owner). Docs updated, data-access plan referenced. Verified: 832 unit + 79 integration Python tests, 204 Node tests, tsc, build; browser checks still pending (report). The Docker volumes were lost at ~10:08 the same day (external cleanup) and the replay data was rebuilt.
- 2026-12-08 - Data access Task 1 (one database login): `blyzk_api` (DML on `twin` and `public`, no DDL, no `alembic_version`) replaces `twin_app` and `blyzk_app` for every backend program and, until Task 19, for Next.js; `Settings` builds `RCA_DATABASE_URL` from `BLYZK_API_PASSWORD`; `infra/db/apply-roles.sh` adopts it on an existing volume (README: Adopt the new login), `alembic/env.py` re-applies the `alembic_version` revoke and the `drop_raw_chunks` grant after each upgrade. Env: `infra/env/api.env` replaces `twin-app.env`.
- 2026-12-08 - Data access Task 4 (auth through FastAPI): sign-in, sign-out, session and change-password are rca-api endpoints (`domains/auth`); Next.js signs in through `lib/api/client.ts` (typed over the generated `lib/api/types.ts`, which replaces `lib/rca/api-types.ts`) and `lib/session.ts` reads the session from `GET /v1/auth/session`. `lib/auth/tokens.ts` is gone, `sessions.ts` keeps only `revokeUserSessions` until Task 5. Behaviour is unchanged except that the change-password form checks "new passwords match" before the current password. With rca-api down the sign-in form says "The service isn't reachable. Try again."