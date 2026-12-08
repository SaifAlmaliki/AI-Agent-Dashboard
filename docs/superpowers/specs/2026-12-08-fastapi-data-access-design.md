# FastAPI as the only database client — design

Date: 2026-12-08 · Status: draft for approval · Scope: the whole blyzk app (Next.js) and `services/rca-service`

## 1. Intent

The Next.js app must stop talking to Postgres. FastAPI (`services/rca-service`) becomes the **only** database client.
Next.js reaches every piece of data through FastAPI's REST API (and the existing plant WebSocket). The API must be
structured so one person can find, change and test any feature in one place.

Why (owner's words, summarised): one system, one owner of the data; the platform must be vendor-agnostic. The pilot
runs everything on one laptop; a later deployment may be Microsoft Azure. No vendor (Vercel, CloudHike) may be wired
into the core.

## 2. Decisions already made (by the owner)

- **Topology (pilot):** everything on the pilot laptop in Docker Compose: Next.js, FastAPI, the job runner, Postgres
  (TimescaleDB image, database `blyzk`). The Vercel deployment is retired for the pilot. Nothing is exposed to the
  internet beyond what Phase 1 already binds to 127.0.0.1.
- **Structure:** one FastAPI backend with clear domain modules (option 1 below).
- **Vendor-agnostic background jobs:** jobs run locally now; the design must let an Azure-hosted runner replace the
  local one later without touching agent or domain code.
- **No data migration** from CloudHike. The local database is built from Alembic migrations only. The bar is: the
  schema is correct and FastAPI runs against it **without errors**.

## 3. Goals, non-goals, anti-goals

**Goals**
1. Zero database access from Next.js: no `db/`, no Drizzle, no `postgres` driver, no `DATABASE_URL`/`DIRECT_URL` in the
   Next.js env. Enforced by an automated tripwire test.
2. Every app feature that exists today keeps working with the same UX: sign-in (lockout, forced password change,
   7-day sliding sessions), user admin, dashboards, agents, chat (streaming, history, approval cards), background
   tasks, widgets (proposals, edits, layout, refresh), schedules (proposals, confirm, run now, cron), usage report,
   cloud-browser sign-ins.
3. One maintainable API: every domain has the same four-file shape; one error model; one paging style; one auth
   dependency; one generated TypeScript client for both plant and app endpoints.
4. The schema is owned by Alembic and **checked**: a test proves the SQLAlchemy table definitions match the migrated
   database, constraints enforce the enums the TS code used to enforce, and the stack starts cleanly from an empty
   volume.
5. Background work (agent tasks, widget refreshes, schedules) runs locally through a job runner behind one interface.

**Non-goals**
- Moving the agent runtime to Python. The OpenAI Agents SDK, Stagehand/Browserbase, Composio MCP, OpenRouter clients,
  file and webpage readers and NDJSON streaming stay in Node.
- Migrating CloudHike data. Deploying to Azure now.
- Changing the plant (twin) API's behaviour. Plant routes keep their paths and payloads.

**Anti-goals (would make this a failure even if it works)**
- Next.js keeps any database credential, or any code path that could open a DB connection.
- A generic "table API" (CRUD mirroring tables) with business rules left in Next.js.
- Two copies of a business rule (e.g. a claim or schedule-due rule implemented in both TS and Python and allowed to
  drift).
- GET requests with side effects (today the widgets/schedules/tasks GETs start runs and write).
- A vendor SDK or vendor-specific header in domain code.

## 4. Constraints

- Plant access stays read-only; `tests/unit/test_no_plant_writes.py` keeps scanning all of `src/rca` (new code avoids
  its banned identifiers).
- One database `blyzk`, Alembic the only migration tool, hand-written SQL migrations (no autogenerate at migration
  time).
- **One database, one technical credential (owner decision).** The database is `blyzk` with two schemas: `twin`
  (plant) and `public` (app). Every backend program (`rca-api`, `rca-jobs`, `ingest-mqtt`, `rca-detect`, the
  collector) connects with the **same** database URL and login `blyzk_api` (read/write both schemas, DML only, no
  DDL); one engine and one pool per process. `blyzk_owner` still runs migrations. The `twin_app` and `blyzk_app` logins
  are removed; `infra/db/roles.sql`, `grants.sql`, `10-init.sh`, the env files, the compose entrypoints and
  `test_schemas.py` change accordingly (the test then checks that `blyzk_api` can do DML on both schemas but no DDL and
  can't touch `alembic_version`).
- **People sign in once, through FastAPI**, and what they may do is set by their role (see §6.3a). Database
  credentials are never used by people.
- No secrets in git. Next 16 conventions (read `node_modules/next/dist/docs/` for route handlers, cookies, `after()`).
- Existing conventions: Python 3.11+, uv, FastAPI, Pydantic v2, SQLAlchemy async + asyncpg, structlog, pytest, ruff;
  Next.js shadcn base-nova UI unchanged.
- Model split for the work: Opus plans and reviews, Sonnet implements (as in Phase 2).

## 5. Approaches considered

1. **One FastAPI backend with domain modules — chosen.** `rca-service` becomes the single backend with two areas,
   *plant* (today's routes, unchanged) and *app* (users, sessions, dashboards, agents, messages, tasks, widgets,
   schedules, usage, browsers, jobs). Each domain: `router` (HTTP), `schemas` (request/response models), `service`
   (rules and state machines), `repository` (SQL). Shared core for engines, auth, errors, paging. One OpenAPI, one TS
   client, one place to add a feature.
2. **A second FastAPI service for app data.** Cleaner process split, but two services, duplicated auth/DB plumbing (or
   a shared package), two clients and two OpenAPI files for one laptop. Rejected: more moving parts, little gain.
3. **A thin generic table API driven by Next.js.** Rejected: rules stay in Next.js, the API mirrors tables, security is
   hard to reason about, not maintainable.

## 6. Design

### 6.1 Backend layout

```
services/rca-service/src/rca/
  api/app.py              create_app: mounts plant routers (existing) + app routers; one exception handler
  api/deps.py             Runtime grows: the one engine (blyzk_api, both schemas) shared by plant and app repositories, jobs dispatcher
  core/
    errors.py             DomainError(code, message, status) hierarchy → one JSON error body
    paging.py             cursor + limit helpers (keyset paging; no offset paging)
    security.py           password hashing (scrypt, byte-compatible format), token hashing, run tokens
  db/
    app_tables.py         SQLAlchemy Core Table definitions for every public table (single source in Python)
  domains/
    auth/        router.py schemas.py service.py repository.py
    users/       …
    dashboards/  …
    agents/      …
    messages/    …   (agent_messages + agent_approvals)
    tasks/       …   (agent_tasks: queue, claims, finish)
    widgets/     …
    schedules/   …   (incl. the one Python implementation of rule → due time / cron lines)
    usage/       …
    browsers/    …   (agent_browsers lease state; Browserbase calls stay in Node)
    jobs/        …   (JobDispatcher interface + local implementation; see 6.6)
  workers/jobs.py         rca-jobs worker (scheduler loop, dead-run sweeper, dispatcher)
  cli.py                  `python -m rca.cli create-admin …` (replaces scripts/create-admin.ts)
```

Plant code (`api/routers/*`, `ingest/*`, `detect/*`) stays where it is; a later tidy-up may move it under
`domains/plant/`, not in this project.

**Rules for every app domain (enforced in review):**
- `router.py` only parses/validates, calls the service, maps the result to a schema. No SQL, no business rules.
- `service.py` holds rules, ownership checks and state machines; it raises `DomainError`s; it calls repositories.
- `repository.py` holds all SQL for its tables, written with SQLAlchemy Core against `db/app_tables.py`. Every
  user-owned query takes the owner id. Claims and state transitions are single statements
  (`UPDATE … WHERE status = … RETURNING`, `INSERT … ON CONFLICT DO NOTHING RETURNING`) or explicit transactions with
  row locks where a read-modify-write is unavoidable (e.g. widget series append, task-count limits).
- `schemas.py` holds Pydantic models; typed JSON payloads (ScheduleRule, SchedulePermissions, WidgetData/Design/Box/
  Appearance, DashboardAppearance, ChatCard, LoginRequest, ActionTaken) become Pydantic models matching today's TS/zod
  shapes exactly (field names and optionality), so stored JSON stays readable by both sides.
- App domains must not import plant modules and must work with the twin disabled (`TWIN_ENABLED=false` skips plant
  routers, Timescale store, bus consumer and tracker in the lifespan) — needed for a future Azure deployment without
  the plant stack.

### 6.2 Schema

- `db/app_tables.py` defines every `public` table, column, default, FK, index and the two partial unique indexes,
  matching migration 0002 plus the new migration below.
- **New migration `0005_app_constraints` (app branch):** CHECK constraints for the text enums (`users.role`,
  `widgets.status`, `widgets.size`, `agent_schedules.status`, `agent_tasks.status`, `agent_tasks.source`,
  `ai_usage.source`, `ai_usage.kind`, `agent_approvals.decision`, `agent_browsers.session_kind`, `agent_messages.role`;
  values from today's TS types), the missing indexes (`agent_tasks(status, dispatched_at)`, `agent_tasks(user_id, source,
  created_at)`, `widgets(user_id)`), and a DB default for `users.id` (`gen_random_uuid()::text`, app may still pass an
  id), and the job columns of §6.6 (drop `job_run_id`/`job_schedule_ids`, add `dispatched_at`/`dispatch_attempts`).
  It runs on an empty table set, so no data checks are needed.
- **Schema check test (integration):** migrate an empty database to heads, then compare `app_tables.metadata` with the
  live schema via Alembic's `compare_metadata` → no differences. A second check runs every repository query once
  against the migrated database (smoke), so "no errors when calling the DB" is proven, not assumed.
- `db/schema.ts` and the Drizzle export test go away with Drizzle. `test_schemas.py` keeps the role-isolation checks.
- Fresh start check: `docker compose up` on an empty volume → `migrate` → `rca-api` ready → `create-admin` → sign in.

### 6.3 Auth

- **FastAPI owns sign-in.** `POST /v1/auth/sign-in` (email, password) applies today's rules exactly: scrypt
  N=32768 r=8 p=1, format `scrypt$N$r$p$salt$key` (existing hashes stay valid — irrelevant without data migration, but
  keeps one format), dummy-hash timing for unknown emails, 5 failures → 15-min lock, atomic counter, disabled users
  refused with the generic error, `last_sign_in_at`. Returns the opaque session token (32 random bytes, base64url),
  stores only its SHA-256; deletes the user's expired sessions.
- **Session use:** the browser keeps talking only to Next.js. Next.js stores the token in the same httpOnly cookie
  (`session_token`, sameSite=lax, secure in production, 7-day sliding) and sends it server-side to FastAPI as
  `Authorization: Bearer <session token>`. FastAPI resolves the principal per request (hash → sessions ⋈ users,
  not disabled, not expired), slides the expiry when less than half is left, and returns the new expiry so Next.js can
  refresh the cookie. `mustChangePassword` is part of the principal; every endpoint except `auth/session`,
  `auth/sign-out` and `auth/change-password` refuses such a principal with a dedicated error code.
- **Endpoints:** `auth/sign-in`, `auth/sign-out`, `auth/session` (who am I + expiry), `auth/change-password` (revokes
  other sessions), `auth/stream-token` (mints the short-lived HS256 JWT for the plant WebSocket — moved from Next.js).
- **Plant routes** accept the same session bearer (one principal dependency for both areas). The 60-s JWT stays only for
  the WebSocket `?token=`. Next.js no longer holds `RCA_SHARED_SECRET`.
- **Background runs:** when the job runner dispatches a run it mints a **run token**: HS256 JWT, `sub` = user id,
  `scope = run`, `task_id`, expiry = job timeout + margin. Node uses it for the FastAPI calls made during that run.
  FastAPI accepts run tokens only on the endpoints an agent run needs (listed in the plan), scoped to that user (and
  for `writeWidgetData`/lease calls, to that agent). No general impersonation header exists.
- `proxy.ts` stays optimistic (cookie present → continue); the real check is the FastAPI call in `getSession`. The
  "configured" gate changes from "`DATABASE_URL` set" to "`RCA_API_URL` set".

### 6.3a Roles and permissions (owner decision; moved here from Phase 5)

Roles: **operator**, **engineer**, **admin** (platform admin). `member` is removed (CHECK constraint in migration
0005, Python and TS role types, rca-api's accepted roles). `create-admin` creates an admin; admins create other users
with a role.

| Permission | Operator | Engineer | Admin |
|---|---|---|---|
| Plant overview, stackers, trends, alarm journal | ✓ | ✓ | ✓ |
| Incidents and timelines | ✓ | ✓ | ✓ |
| Dismiss an incident (name and user id stored as today: `dismissed_by`, `dismissed_by_sub`, `dismissed_at`, reason) | ✓ | ✓ | ✓ |
| AI agents, dashboards, widgets, schedules (own) | ✓ | ✓ | ✓ |
| Change plant rules (ignore list, anomaly settings), run recompute | – | ✓ | ✓ |
| Approve RCA findings (Phase 4, permission defined now) | – | ✓ | ✓ |
| Manage users and roles; usage report for everyone | – | – | ✓ |

Permissions are named (e.g. `plant.read`, `incidents.dismiss`, `agents.use`, `plant.configure`, `rca.approve`,
`users.manage`, `usage.read_all`) and mapped to roles in **one** table in `core/permissions.py`. Every endpoint
declares the permission it needs through one dependency (`require(Permission.X)`); no role checks anywhere else.
Next.js reads the principal's permissions from `auth/session` to show or hide UI (display only; FastAPI enforces).
A test asserts every route declares a permission (or is explicitly public: health, sign-in).

### 6.4 API conventions

- Paths: flat REST under `/v1` (`/v1/auth/...`, `/v1/users`, `/v1/dashboards`, `/v1/agents/{id}/messages`, …). Plant
  paths unchanged. OpenAPI tags `plant` and one tag per app domain.
- Errors: one body `{"detail": "<human message>", "code": "<machine_code>"}` for every non-2xx, produced by one handler
  from `DomainError` subclasses (`NotFound`, `Forbidden`, `Conflict`, `Validation`, `LimitReached`,
  `PasswordChangeRequired`, `Locked`, …). Plant errors adopt the same body (keeps `detail`, adds `code`).
- Ownership: a resource the principal doesn't own is `404` (not `403`), as today.
- Paging: keyset (`before` cursor + `limit`); messages page by `seq`, as today.
- Naming (owner decision): one style for the whole API — camelCase for every JSON field and query parameter, app and
  plant alike (plant moves over in the plan's Task 17); kebab-case URL path segments; snake_case only inside SQL.
- Idempotency/claims: endpoints that answer a card or claim a run return `409` with a code when already handled.
- Contract: `openapi.json` committed and pinned by `test_openapi.py` (path set updated per domain); `npm run rca:types`
  generates `lib/rca/api-types.ts` (renamed to `lib/api/types.ts`); the Next.js client is typed for all methods.

### 6.5 Next.js side

- One server-only client module `lib/api/client.ts` (typed from the generated paths for GET/POST/PATCH/PUT/DELETE):
  takes the session token (from the cookie) or a run token, sets the bearer, a timeout, maps errors to
  `{ ok: false, status, code, detail }`. `lib/rca/client.ts` becomes a thin plant wrapper over it.
- Every Drizzle module is replaced by calls to this client, domain by domain. Server Actions and route handlers keep
  their shape (forms and UI unchanged); they just call the API.
- The plant BFF (`app/api/rca/[...path]`) stays for browser-side fetches; app-side browser fetches use the existing
  `/api/...` route handlers, which now forward to FastAPI.
- Removed: `db/`, `drizzle-orm`, `postgres`, `scripts/create-admin.ts` (replaced by the Python CLI), `lib/jobs.ts`
  CloudHike client, `lib/setup/cloudhike-api.ts`, the CloudHike OAuth routes, the setup wizard's CloudHike/DB steps,
  `DATABASE_URL`/`DIRECT_URL`/`JOBS_*`/`CLOUDHIKE_*` env vars, `RCA_SHARED_SECRET` in Next.js.
- Kept in Next.js: agent runtime, approval sealing (`AGENT_SECRETS_KEY`), Composio and Browserbase calls, streaming
  chat, file/webpage readers.
- Setup: no wizard. If no admin exists, the sign-in page shows the one command to create one
  (`docker compose exec rca-api python -m rca.cli create-admin --email … --name …`, prints a generated password).
- Tripwire test (Next): fails if any file imports `drizzle-orm`, `postgres`, `@/db` or reads `DATABASE_URL`.

### 6.6 Background jobs (vendor-agnostic)

- **Interface** (Python, `domains/jobs`): `JobDispatcher.dispatch(task)` — start a queued `agent_tasks` row now — with
  one pilot implementation `LocalHttpDispatcher`: POST to the Next.js run route with an HMAC signature
  (`x-blyzk-signature: t=…,v1=…`, HMAC-SHA256 over `t.body`, shared `JOBS_SIGNING_SECRET`, ≤ 300 s skew — the same
  scheme the CloudHike routes verify today, renamed). The body carries the task id and the run token. A future Azure
  implementation (e.g. a queue + Container Apps job) implements the same interface; Next.js run routes stay the same.
- **Queue = the database.** `agent_tasks` is the queue (statuses, the two partial unique indexes, claims). Schedules and
  widget refresh rules live in `agent_schedules`/`widgets` as today. There are no external cron entries anymore
  (`job_schedule_ids` columns become unused; dropped in migration 0005).
- **`rca-jobs` worker** (new Compose service, same image, the same `blyzk_api` URL as rca-api, advisory lock so only one runs):
  every 15 s — (1) end dead runs (older than timeout + 60 s → failed, as today), (2) find due schedules and overdue
  widgets using the **one Python implementation** of the rule → due-time logic (ported from `lib/schedules` with a
  shared test-vector file so behaviour is identical to today's TS), (3) claim them (`INSERT … ON CONFLICT DO NOTHING`),
  (4) dispatch queued tasks through `JobDispatcher`, respecting a concurrency cap.
- **Runs in Node:** the Next.js run route (`/api/jobs/agent-tasks`, kept, re-signed) verifies the signature, claims the
  task via FastAPI (`queued → running`), runs the agent with the run token, and reports the result
  (`tasks/{id}/finish`). Locally there is no function time limit (`next start`); `maxDuration` exports stay harmless.
- **No side-effect GETs:** the widgets, schedules and tasks GETs become pure reads; "Run now" and "Update now" create a
  queued task through a POST, which the worker (or an immediate dispatch from the API) picks up.
- `start_background_task` is always available (jobs always exist now).
- **Dispatch = acknowledge and run.** The Next.js run route verifies the signature, claims the task through FastAPI
  (`queued → running`), replies `202`, and runs the agent after the response (`after()` in the long-lived
  `next start` process). The worker's concurrency cap counts `running` rows. Each dispatch sets
  `agent_tasks.dispatched_at` and increments `dispatch_attempts`; a task still `queued` 60 s after its last dispatch
  is dispatched again (Next.js was down or the request was lost), at most 3 attempts, then it is failed with a clear
  error. A task that dies while `running` is ended by the dead-run sweeper, as today. Migration 0005 drops the
  CloudHike-only columns `agent_tasks.job_run_id`, `widgets.job_schedule_ids` and `agent_schedules.job_schedule_ids`
  and adds `dispatched_at` and `dispatch_attempts` (index on `(status, dispatched_at)` instead of `job_run_id`).

### 6.7 Rules that move vs display code that stays

- **Move to Python (authoritative, one copy):** the schedule rule → due-time / next-run logic (FastAPI returns
  `next_run_at` in schedule and widget responses), widget-edit merging (`applyWidgetEdit` → the widgets service, inside
  the same transaction as the claim), every limit and claim (`hasRoomForWidget`/`Schedule`, active-task caps, single-use
  approvals), dead-run detection, overdue detection.
- **Stay in TS as display-only code:** `describeRule` and other text formatting of rules, date/time formatting, and
  anything that only renders data FastAPI returned. Display code never decides what runs or when.
- **Approval-card expiry:** Node keeps sealing and opening tokens (`AGENT_SECRETS_KEY` stays in Node only). When Node
  seals a card it also writes a plain `expiresAt` (ISO) into the card; FastAPI's message page marks unanswered cards
  whose `expiresAt` has passed as `expired` and strips the token of answered or expired cards. The `ChatCard` model
  gains this one field (fine: no data migration). Node still opens the token when the card is answered, so a forged
  `expiresAt` can't authorise anything.

### 6.8 Deletes with outside cleanup

User and agent deletes keep today's behaviour and warnings, in two steps: (1) `POST …/disable` (FastAPI disables the
user, or hides the agent, revokes sessions/run access, and returns what needs outside cleanup: Browserbase context ids,
Composio user id, agent ids); (2) Node does the Browserbase and Composio cleanup best-effort, collecting warnings;
(3) `DELETE …` removes the rows (cascades). If step 2 fails, step 3 still runs and the UI shows the warnings, as today.

### 6.9 Running Next.js

Next.js gets a production image and a Compose service `web` (port 3000 on 127.0.0.1), alongside `rca-api` and
`rca-jobs`; inside Compose, services find each other by service name (`RCA_API_URL=http://rca-api:8080`, dispatcher →
`http://web:3000`). `npm run dev` on the host keeps working for development: it talks to `http://127.0.0.1:8080`, and
the worker can be pointed at the host with `JOBS_TARGET_URL=http://host.docker.internal:3000`. Secrets come from env
files outside git; `NEXT_PUBLIC_*` values are build args. Stagehand stays a server external package.

## 7. What's decided vs left to the builder

**Decided here:** everything in §2 and §6 (layout, four-file rule, one API engine + plant-worker role, Core tables + schema check,
migration 0005 contents, auth flow and tokens, error/paging conventions, client shape, removals, the job interface,
signed local dispatch with acknowledge-and-run, `rca-jobs` worker, no side-effect GETs, rules vs display code,
approval `expiresAt`, two-step deletes, the `web` Compose service, setup via CLI).

**Calls made by the designer (not discussed with the owner; check while reading):** acknowledge-and-run dispatch with
re-dispatch after 60 s / 3 attempts; dropping the CloudHike-only columns; `expiresAt` on approval cards; `describeRule`
stays TS display code while due-time logic moves to Python; two-step deletes; a `web` image + Compose service with
`npm run dev` still supported; no setup wizard (CLI for the first admin). (Owner decisions: one technical DB credential
`blyzk_api` for every backend program — `twin_app` and `blyzk_app` removed; roles operator/engineer/admin, §6.3a.)

**Left to the builder (the plan):**
- The exact endpoint list per domain (derive from `.superpowers/sdd/data-access-inventory.md`, one endpoint per
  current lib function or action, merged where the UI always calls them together).
- Task order, as long as auth/session comes first (every request depends on it) and the Drizzle removal + tripwire
  comes last.
- Pydantic model names, file split inside a domain if one file grows past ~400 lines.
- The concurrency cap and the poll interval values (start: 3 concurrent runs, 15 s).

## 8. Risks

- **Latency:** every page now makes at least one HTTP call to FastAPI on localhost (≈ 1–3 ms). Acceptable; React
  `cache()` keeps it to one session call per request.
- **Schedule rule port:** the Python port must match today's TS rules exactly → shared vectors, tests on both sides
  until TS evaluation is deleted.
- **Agent runs mid-flight:** ~15 FastAPI calls per run (worst case); run-token scope must cover exactly those.
- **Size:** ~75 lib functions, ~27 routes, 6 action files → a large plan (estimate 20–25 tasks).
