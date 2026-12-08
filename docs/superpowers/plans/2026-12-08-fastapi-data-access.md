# FastAPI as the only database client — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Next.js stops talking to Postgres; `services/rca-service` (FastAPI) becomes the only database client, with one login `blyzk_api`, domain modules, one error model, one principal dependency and a local job runner behind one interface.

**Architecture:** One FastAPI backend: plant routers (unchanged paths) + app domains under `src/rca/domains/<domain>/{router,schemas,service,repository}.py` on SQLAlchemy Core tables in `src/rca/db/app_tables.py`. Next.js keeps the agent runtime and UI and calls FastAPI through one typed server-only client `lib/api/client.ts` with the session token (cookie) or a run token. Background work: `agent_tasks` is the queue; a `rca-jobs` worker sweeps, finds due work with the one Python rule implementation, and dispatches through `JobDispatcher` (`LocalHttpDispatcher` → signed POST to the Next.js run route).

**Tech Stack:** Python 3.11+, uv, FastAPI, Pydantic v2, SQLAlchemy async Core + asyncpg, Alembic (hand-written SQL), PyJWT, structlog, httpx, tzdata, pytest, ruff · Next.js 16.2, React 19.2, TypeScript 5, node:test, openapi-typescript · Docker Compose, TimescaleDB pg17.

**Spec:** `docs/superpowers/specs/2026-12-08-fastapi-data-access-design.md` (binding). Inventory of today's code: `.superpowers/sdd/data-access-inventory.md`.

## Global Constraints

- **One database `blyzk`** with schemas `twin` (plant) and `public` (app). **One technical DB credential `blyzk_api` for every backend program** (`rca-api`, `rca-jobs`, `ingest-mqtt`, `rca-detect`, the collector, replay): DML on `twin` and `public`, **no DDL, no `alembic_version`**; one engine and one pool per process. **`blyzk_owner` runs migrations.** **`twin_app` and `blyzk_app` are removed.**
- **Transition rule for Next.js:** from Task 1 until Task 19, Next.js modules not yet moved keep using Drizzle with `DATABASE_URL=postgresql://blyzk_api:…@127.0.0.1:5432/blyzk` (temporary; `.env.example` says so). Task 19 deletes `DATABASE_URL`, Drizzle and `postgres`. Every task leaves `npm run dev` + the compose stack fully working.
- **Next.js has zero DB access at the end** — enforced by the tripwire test of Task 19 (fails on `drizzle-orm`, `postgres`, `@/db`, `DATABASE_URL`, `DIRECT_URL`).
- **Roles `operator`, `engineer`, `admin`** (`member` removed). Permissions and their role mapping live in **one** table in `src/rca/core/permissions.py`:

  | Permission | operator | engineer | admin |
  |---|---|---|---|
  | `plant.read` (overview, stackers, trends, alarm journal) | ✓ | ✓ | ✓ |
  | `incidents.read` (incidents and timelines) | ✓ | ✓ | ✓ |
  | `incidents.dismiss` (stores `dismissed_by`, `dismissed_by_sub`, `dismissed_at`, reason as today) | ✓ | ✓ | ✓ |
  | `agents.use` (agents, dashboards, widgets, schedules — own) | ✓ | ✓ | ✓ |
  | `plant.configure` (ignore list, anomaly settings, recompute) | – | ✓ | ✓ |
  | `rca.approve` (Phase 4, defined now) | – | ✓ | ✓ |
  | `users.manage` | – | – | ✓ |
  | `usage.read_all` | – | – | ✓ |

  Every endpoint declares its need through `require(...)`; no role checks anywhere else (Python or TS). Next.js reads `permissions` from `auth/session` for display only.
- **One error body** for every non-2xx: `{"detail": "<human message>", "code": "<machine_code>"}`. App `detail` strings are today's user-facing messages verbatim, so Next route handlers forward `{ error: detail }` with the same status and the UI is unchanged.
- **Four-file domain rule:** `router.py` parses/validates, calls the service, maps to a schema — no SQL, no rules. `service.py` holds rules, ownership checks, state machines, raises `DomainError`. `repository.py` holds all SQL, SQLAlchemy Core against `db/app_tables.py`; every user-owned query takes the owner id; claims/transitions are single statements (`UPDATE … WHERE status = … RETURNING`, `INSERT … ON CONFLICT DO NOTHING RETURNING`) or a transaction with `FOR UPDATE` where read-modify-write is unavoidable. `schemas.py` holds Pydantic models. A domain may call another domain's `service`/`repository`, never its router. Split a file past ~400 lines.
- **One naming style for the whole API (owner decision): camelCase** for every JSON field (request and response bodies, WebSocket stream messages) and every query parameter, app and plant alike. URL path segments are lowercase kebab-case (`/stream-token`, `/generated-password`). Database columns stay snake_case (SQL only, never visible in the API). App models use `rca.core.app_model.AppModel` (`alias_generator=to_camel`, `populate_by_name=True`; FastAPI serialises by alias), matching today's TS shapes field-for-field. Stored JSON (`cards`, `data`, `design`, `rule`, …) is written with `exclude_unset=True` so optional TS fields never gain `null`. Plant schemas and query parameters move onto the same convention in Task 17; until then they keep their Phase-2 snake_case.
- **No side-effect GETs.** Every GET is a pure read. Runs start only through POSTs or the worker.
- **One Python implementation of schedule due-time logic** (`src/rca/domains/schedules/rule.py`). The TS `nextRunAfter`/`ruleProblem` remain only as display/early-feedback code (form preview, tool hints) and are pinned to Python by the shared vector file `services/rca-service/tests/fixtures/schedule_vectors.json`, run by both test suites for as long as the TS copy exists. Display code never decides what runs or when.
- **Plant stays read-only;** `tests/unit/test_no_plant_writes.py` is unchanged and keeps scanning all of `src/rca` — never name anything `set_value`, `write_value`, `set_attribute`, `call_method`, …, and never call `.publish(` outside its allowed files.
- **App domains never import plant modules** and work with `TWIN_ENABLED=false`.
- **No secrets in git.** Every new secret goes into a git-ignored env file with a `*.example` holding `REPLACE_ME`.
- **Modular, reuse first — copy-paste is an Important review finding.** Reuse `rca.core.lock.WriterLock`, `rca.core.db.create_engine`, `rca.workers.runtime.run_main`, the existing integration provisioning, `lib/api/client.ts` and the cleanup helpers named in Interfaces.
- **Next 16 differs from training data:** before touching route handlers, cookies, `after()`, proxy, server actions, env vars or `output`, read the matching file in `node_modules/next/dist/docs/01-app/` (`01-getting-started/15-route-handlers.md`, `16-proxy.md`, `02-guides/server-actions.md`, `02-guides/environment-variables.md`, `02-guides/self-hosting.md`, `03-api-reference/04-functions/after.md`, `cookies.md`, `05-config/01-next-config-js/output.md`). Heed deprecation notices.
- **Existing UX unchanged:** pages, forms, messages, statuses and polling behave as today, except where the spec removes something (setup wizard, CloudHike, the "jobs unavailable" note).
- **Library facts:** before using an API of `openapi-typescript`, `httpx`, `zoneinfo`/`tzdata`, Alembic `compare_metadata`, FastAPI dependencies or Next.js, check current docs (Context7 or `node_modules/next/dist/docs`).
- **Verification sets** (run from the stated directory; every task lists which it needs):
  - **V-PY** (`services/rca-service`): `uv run ruff check src tests` → no errors; `uv run pytest -q` → all pass.
  - **V-INT** (`services/rca-service`): `$env:RCA_TEST_DATABASE_URL="postgresql+asyncpg://postgres:dev@127.0.0.1:5433/postgres"; uv run pytest -m integration -q` → all pass (start the test DB container as in `services/rca-service/README.md` first).
  - **V-CONTRACT**: `uv run python -m rca.api.export_openapi` (in `services/rca-service`), then `npm run rca:types` (repo root) → `git diff --stat` shows only intended contract changes; `test_openapi.py` passes.
  - **V-TS** (repo root): `npm test` → pass; `npx tsc --noEmit` → no errors; `npm run build` → succeeds.
  - **V-E2E**: `docker compose up -d --build` (the dev stack, **never `down -v` on `blyzk-db`**), `npm run dev`, then the task's listed browser/API checks; `docker compose logs rca-api rca-jobs` show no tracebacks.
- Do not commit; the controller commits after review.

## Review Focus

1. **Stored JSON round-trip** — a card, widget design/data or rule saved by Node and read back through FastAPI must keep its exact shape: no added `null`s for absent optional fields, legacy fields kept (`cadence`, `layouts`, `medium`, `form`-less designs). Pinned by `test_message_cards_round_trip_unchanged` (Task 8) and `test_widget_payloads_round_trip_unchanged` (Task 14).
2. **Daylight-saving and past/one-time rules** — due times across DST changes, a `once` rule in the past, a monthly day 28, intervals across midnight must match today's TS exactly. Pinned by the DST and edge rows of `schedule_vectors.json` (Task 11), run in Python and TS.
3. **FastAPI down or slow** — Next must answer `503 {error}` from routes and show a readable message (sign-in: "The service isn't reachable. Try again."), never a stack trace or hang. Pinned by `client maps network failures and timeouts to 503 unreachable` and `missing RCA_API_URL is 503 unreachable` (Task 4) plus Task 4's E2E with `rca-api` stopped.
4. **Double submits and two tabs** — design pick, edit apply, schedule confirm, approval answer, task claim and lease CAS hit twice concurrently: exactly one succeeds, the other gets today's 409 message. Pinned by `asyncio.gather` tests in Tasks 8, 12, 14, 15, 10.
5. **Malformed or foreign ids** — a non-UUID or someone else's id in any path gives `404 not_found` (never 500 from a uuid cast, never 403). Pinned by `test_malformed_and_foreign_ids_are_404` in every domain task (shared helper `assert_not_found_for_bad_ids`, Task 3).

---

### Task 1: One database login `blyzk_api`

**Files:**
- Modify: `infra/db/roles.sql`, `infra/db/grants.sql`, `infra/db/10-init.sh`, `docker-compose.yml`, `services/rca-service/alembic/env.py`, `infra/env/db.env.example`, `services/rca-service/.env.example`, `.env.example`, `scripts/dev-replay.ps1`, `services/rca-service/README.md` (roles, env tables, "Adopt the new login on an existing volume"), `CLAUDE.md` (Stack roles line, infra lines, Progress Log)
- Create: `infra/db/apply-roles.sh`, `infra/env/api.env.example`
- Delete: `infra/env/twin-app.env.example`
- Test: `services/rca-service/tests/integration/conftest.py`, `tests/integration/test_schemas.py`, `tests/integration/test_timescale_store.py`, `tests/integration/test_derived_timescale.py`

**Interfaces:**
- Produces: role `blyzk_api` (password session setting `blyzk.api_password`, env `BLYZK_API_PASSWORD`); env file `infra/env/api.env` (`BLYZK_API_PASSWORD`); compose anchor builds `RCA_DATABASE_URL=postgresql+asyncpg://blyzk_api:${BLYZK_API_PASSWORD}@db:5432/blyzk`; integration `TestDatabase(owner_url, api_url)`; fixture `migrated_url` returns `api_url`; `alembic/env.py` constant `RUNTIME_ROLE = "blyzk_api"` and `_runtime_role_grants(connection)`.

- [ ] **Step 1: Rewrite the role tests in `tests/integration/test_schemas.py`** (keep the migration/branch/hypertable/plain-Postgres tests unchanged):
  - `test_blyzk_api_writes_both_schemas`: as `api_url`, INSERT+DELETE `twin.tag_points` (INSERT_POINT) and `public.users` (INSERT_USER) in one transaction succeed.
  - `test_blyzk_api_cannot_change_the_schema`: `CREATE TABLE twin.nope (id int)` and `CREATE TABLE public.nope (id int)` → `ProgrammingError` "permission denied".
  - `test_blyzk_api_cannot_touch_the_migration_state`: `UPDATE public.alembic_version SET version_num='0'` → "permission denied"; also `SELECT` → "permission denied".
  - `test_retired_logins_do_not_exist`: `SELECT rolname FROM pg_roles WHERE rolname IN ('twin_app','blyzk_app')` → empty.
  - In `test_timescale_store.py`: rename `test_twin_app_can_drop_old_chunks` → `test_blyzk_api_can_drop_old_chunks`; replace `test_blyzk_app_cannot_call_drop_raw_chunks` with `test_public_cannot_call_drop_raw_chunks` asserting `has_function_privilege('public', 'twin.drop_raw_chunks(timestamptz)', 'EXECUTE')` is false.
  - `conftest.py`: `PASSWORDS = {"blyzk_owner": "test-owner", "blyzk_api": "test-blyzk-api"}`; settings `blyzk.owner_password`, `blyzk.api_password`; `TestDatabase(owner_url, api_url)`; `engine`/`migrated_url` use `api_url`; comments say `blyzk_api`.
- [ ] **Step 2: Run** V-INT → FAIL (role `blyzk_api` missing).
- [ ] **Step 3: Implement.**
  - `roles.sql`: roles `blyzk_owner` (`blyzk.owner_password`) and `blyzk_api` (`blyzk.api_password`), same create-or-alter loop.
  - `grants.sql`: CONNECT to `blyzk_owner, blyzk_api`; `GRANT USAGE ON SCHEMA twin, public TO blyzk_api`; default privileges for `blyzk_owner` in both schemas (S/I/U/D on tables, USAGE/SELECT on sequences) to `blyzk_api`; `GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA twin, public TO blyzk_api` and `USAGE, SELECT ON ALL SEQUENCES` (for existing volumes); then, guarded by `to_regclass('public.alembic_version')`, `REVOKE ALL ON public.alembic_version FROM blyzk_api`; guarded by `to_regprocedure('twin.drop_raw_chunks(timestamptz)')`, `GRANT EXECUTE … TO blyzk_api`; finally a `DO` loop over `twin_app`, `blyzk_app` that exist: `DROP OWNED BY %I; DROP ROLE %I`.
  - `apply-roles.sh`: validates `POSTGRES_PASSWORD`, `BLYZK_OWNER_PASSWORD`, `BLYZK_API_PASSWORD` (same `need`/`url_safe` checks), runs `roles.sql` on `postgres`, then `grants.sql` on `blyzk`. `10-init.sh` keeps the checks, creates the database, then calls `apply-roles.sh` (mounted at `/opt/blyzk-init/apply-roles.sh`).
  - `alembic/env.py`: after `context.run_migrations()` inside the same transaction call `_runtime_role_grants(connection)`: if role `blyzk_api` exists → `REVOKE ALL ON TABLE public.alembic_version FROM blyzk_api`; if `twin.drop_raw_chunks(timestamptz)` exists → `GRANT EXECUTE` to it. (0002/0004 stay untouched.)
  - Compose: anchor `env_file: [services/rca-service/.env, infra/env/api.env]`, entrypoint uses `blyzk_api`/`BLYZK_API_PASSWORD`; every service that listed `twin-app.env` lists `api.env`; mount `apply-roles.sh`. Header comment updated.
  - Env examples: `db.env.example` drops `TWIN_APP_PASSWORD`/`BLYZK_APP_PASSWORD`, adds `BLYZK_API_PASSWORD`; `api.env.example` holds `BLYZK_API_PASSWORD=REPLACE_ME`; root `.env.example` `DATABASE_URL=postgresql://blyzk_api:REPLACE_ME@127.0.0.1:5432/blyzk` with the comment "temporary until Next.js stops using the database". `dev-replay.ps1` copies `api.env` and prints the new matching-password hint.
  - README "Adopt the new login on an existing volume": put `BLYZK_API_PASSWORD` in `db.env` and `api.env`, `docker compose up -d db` (recreates with the new env), `docker compose exec db sh /opt/blyzk-init/apply-roles.sh`, `docker compose run --rm migrate`, update `.env.local` `DATABASE_URL`.
- [ ] **Step 4: Run** V-INT → PASS; V-PY → PASS.
- [ ] **Step 5: E2E:** on the existing volume follow the README adoption steps; `docker compose up -d`; `docker compose exec rca-api env` shows no `TWIN_APP_PASSWORD`/`BLYZK_APP_PASSWORD`/`POSTGRES_PASSWORD`; `/v1/assets` answers with a dev token; `npm run dev` with the new `DATABASE_URL` signs in and opens a dashboard and the plant overview.

---

### Task 2: App tables in Python, migration 0005, schema check, `TWIN_ENABLED`

**Files:**
- Create: `services/rca-service/src/rca/db/__init__.py`, `src/rca/db/app_tables.py`, `alembic/versions/0005_app_constraints.py`, `src/rca/core/app_model.py`, `tests/integration/test_app_schema.py`, `tests/integration/test_repository_smoke.py`, `tests/unit/test_twin_disabled.py`
- Modify: `src/rca/core/settings.py`, `src/rca/api/app.py`, `src/rca/api/deps.py`, `src/rca/api/routers/health.py`, `tests/integration/test_schemas.py` (heads `{"0004","0005"}`, `0005.down_revision == "0002"`; keep the FK=22 and partial=2 checks, rename the test to `test_app_schema_keeps_its_foreign_keys_and_partial_indexes`), `services/rca-service/README.md`

**Interfaces:**
- Produces:
  - `rca.db.app_tables.metadata: MetaData` and `Table` objects `users, sessions, dashboards, agents, agent_browsers, widgets, agent_schedules, agent_tasks, agent_messages, agent_approvals, ai_usage` — every column/default/FK/index of 0002 plus 0005 (including `agent_tasks.dispatched_at timestamptz NULL`, `agent_tasks.dispatch_attempts int NOT NULL DEFAULT 0`, and, until Task 16, the still-existing `job_run_id`, `job_schedule_ids` columns). `CheckConstraint`s named `<table>_<column>_check`.
  - Enum value tuples exported from `app_tables.py` (single source for schemas and services): `WIDGET_STATUSES=("proposed","active","applied")`, `WIDGET_SIZES=("small","medium","large")`, `SCHEDULE_STATUSES=("proposed","active","declined","finished")`, `TASK_STATUSES=("queued","running","succeeded","failed")`, `TASK_SOURCES=("chat","widget","schedule")`, `USAGE_SOURCES=("chat","task","widget","schedule")`, `USAGE_KINDS=("agent","browser","web_search")`, `APPROVAL_DECISIONS=("approved","declined")`, `SESSION_KINDS=("agent","login")`, `MESSAGE_ROLES=("user","agent")`. (`users.role` CHECK comes in Task 5.)
  - `rca.core.app_model.AppModel(BaseModel)` — camelCase aliases, `populate_by_name=True`, `from_attributes=True`.
  - `Settings.TWIN_ENABLED: bool = True`.
  - `Runtime.engine: AsyncEngine`; `Runtime.store/derived/tracker/consumer` become `… | None` (None when twin disabled). `create_app(settings=None, *, store=None, derived=None, bus_source=None, template=None, engine: AsyncEngine | None = None)` — always creates one engine from `RCA_DATABASE_URL` unless injected; plant stores reuse it.
  - `tests/integration/test_repository_smoke.py`: `SMOKE_CALLS: dict[str, Callable[[AsyncConnection], Awaitable[object]]]` keyed `"<domain>.<function>"`; later tasks add entries.

- [ ] **Step 1: Write failing tests.**
  - `test_app_schema.py::test_app_tables_match_the_migrated_schema`: on the owner engine, `run_sync(lambda c: compare_metadata(MigrationContext.configure(c), app_tables.metadata))` filtered to schema `public`, excluding `alembic_version` → `[]`.
  - `::test_text_enums_are_checked` parametrized over every (table, column, bad value `"nope"`) in the 0005 list → `IntegrityError` whose message names `<table>_<column>_check`.
  - `::test_users_id_defaults_to_a_uuid`: insert a user without `id` → returned id matches the UUID regex.
  - `::test_new_indexes_exist`: `pg_indexes` contains `agent_tasks_status_dispatched_at_idx`, `agent_tasks_user_source_created_idx`, `widgets_user_id_idx`.
  - `test_repository_smoke.py::test_every_repository_function_is_smoked`: imports every `rca.domains.*.repository` module, collects public `async def`s, asserts each `"<domain>.<name>"` is in `SMOKE_CALLS` (empty set passes now); `::test_smoke_calls_run` runs each entry once on the `api_url` engine inside a rolled-back transaction.
  - `test_twin_disabled.py::test_twin_disabled_skips_plant_routes_and_bus`: `create_app(settings with TWIN_ENABLED=False)` → no `/v1/assets` route, `/v1/health` 200, lifespan starts without a bus or store.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_twin_disabled.py -q` and V-INT → FAIL.
- [ ] **Step 3: Implement.** `0005_app_constraints` (`revision="0005"`, `down_revision="0002"`, hand-written SQL): CHECKs for `widgets.status`, `widgets.size`, `agent_schedules.status`, `agent_tasks.status`, `agent_tasks.source`, `ai_usage.source`, `ai_usage.kind`, `agent_approvals.decision`, `agent_browsers.session_kind` (NULL allowed), `agent_messages.role` with the tuples above; indexes `agent_tasks_status_dispatched_at_idx (status, dispatched_at)`, `agent_tasks_user_source_created_idx (user_id, source, created_at)`, `widgets_user_id_idx (user_id)`; `ALTER TABLE users ALTER COLUMN id SET DEFAULT gen_random_uuid()::text`; `ADD COLUMN dispatched_at`, `dispatch_attempts`. Downgrade reverses. The column drops and the role CHECK are deliberately not here (Tasks 16 and 5) so Drizzle keeps working. `app.py`: when `TWIN_ENABLED` is false skip plant routers, stores, tracker warm, bus consumer; `/v1/ready` checks the DB with `SELECT 1` and the bus only when twin is enabled. `db/schema.ts` is not touched (it ignores the additive columns).
- [ ] **Step 4: Run** V-PY, V-INT → PASS.
- [ ] **Step 5: E2E:** `docker compose run --rm migrate` on the dev volume → heads `0004, 0005`; `npm run dev` still signs in, creates a widget proposal in chat, picks it.

---

### Task 3: Core — errors, paging, security, permissions, principal dependency

**Files:**
- Create: `src/rca/core/errors.py`, `src/rca/core/paging.py`, `src/rca/core/security.py`, `src/rca/core/permissions.py`, `tests/unit/test_errors.py`, `tests/unit/test_paging.py`, `tests/unit/test_security.py`, `tests/unit/test_permissions.py`, `tests/unit/test_principal.py`, `tests/unit/test_route_permissions.py`, `tests/fixtures/scrypt_vector.json`, `tests/helpers.py`
- Modify: `src/rca/core/auth.py`, `src/rca/api/deps.py`, `src/rca/api/app.py`, `src/rca/core/lock.py` (key parameter), `tests/conftest.py`, existing plant unit tests that compare full error bodies

**Interfaces:**
- Produces:
  - `errors.py`: `class DomainError(Exception)` with class defaults `status=400`, `code="bad_request"`, `__init__(self, detail: str, *, code: str | None = None, status: int | None = None)`; subclasses `NotFound(404,"not_found")`, `Unauthorized(401,"unauthorized")`, `Forbidden(403,"forbidden")`, `Conflict(409,"conflict")`, `Validation(400,"invalid")`, `LimitReached(409,"limit_reached")`, `Gone(410,"gone")`, `Locked(423,"locked")`, `PasswordChangeRequired(403,"password_change_required")`, `Unavailable(503,"unavailable")`. `install_error_handlers(app: FastAPI) -> None`: `DomainError` → its status/body; `HTTPException` → `{detail, code}` with `STATUS_CODES = {400:"bad_request",401:"unauthorized",403:"forbidden",404:"not_found",405:"method_not_allowed",409:"conflict",413:"too_large",422:"invalid_request",503:"unavailable"}` (fallback `"http_<status>"`), keeps headers; `RequestValidationError` → 422 `{"detail": "The request isn't valid.", "code": "invalid_request"}`.
  - `paging.py`: `def limit_query(default: int, maximum: int) -> Any` (an `Annotated[int, Query(ge=1, le=maximum)]` default); `def keyset_page(rows: Sequence[T], limit: int, cursor: Callable[[T], C]) -> tuple[list[T], C | None]` (rows fetched with `limit + 1`, newest first; returns the first `limit` and the cursor of the last kept row when more exist).
  - `security.py`: `hash_password(plain: str) -> str` (scrypt N=32768 r=8 p=1, salt 16, key 64, maxmem 64 MiB, `scrypt$N$r$p$saltB64$keyB64` std base64 with padding), `verify_password(plain: str, stored: str) -> bool` (constant time, False on any malformed input), `DUMMY_PASSWORD_HASH: str`, `password_problem(plain: str) -> str | None` ("Use at least 8 characters." / "Use at most 128 characters."), `generate_password() -> str` (16 chars from `abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789`, `secrets`), `new_session_token() -> str` (32 random bytes, base64url no padding), `hash_token(token: str) -> str` (SHA-256 hex), `@dataclass(frozen=True) RunClaims(sub: str, agent_id: str, task_id: str, exp: int)`, `sign_run_token(*, user_id: str, agent_id: str, task_id: str, secret: str, ttl_s: int, now: float | None = None) -> str` (HS256, `iss="blyzk"`, `aud="blyzk-run"`, `scope="run"`), `verify_run_token(token: str, secret: str, now: float | None = None) -> RunClaims` (raises `AuthError`).
  - `permissions.py`: `class Permission(StrEnum)` with the eight values of Global Constraints; `Role = Literal["operator","engineer","admin"]`; `ROLES: frozenset[str]`; `ROLE_PERMISSIONS: Mapping[Role, frozenset[Permission]]`; `permissions_for(role: str) -> frozenset[Permission]` (unknown role → empty).
  - `core/auth.py`: `Principal(sub: str, name: str, role: str, kind: Literal["session","run","stream"] = "stream", email: str = "", must_change_password: bool = False, session_expires_at: datetime | None = None, session_id: str | None = None, task_id: str | None = None, agent_id: str | None = None)` with property `permissions -> frozenset[Permission]`. `verify_token`/`sign_token` (WS JWT, `aud="rca-api"`) unchanged except roles come from `permissions.ROLES | {"member"}`; on the legacy bearer path a `member` token is read as `operator`, so today's members keep plant access until Task 5 removes the role (the legacy path itself goes in Task 17).
  - `api/deps.py`: `class PrincipalSource(Protocol)`: `async def for_session(self, token: str) -> Principal | None` and `async def for_run(self, claims: RunClaims) -> Principal | None`. `Runtime.principals: PrincipalSource`. `require_principal(runtime, credentials) -> Principal`: no bearer → `Unauthorized("Please sign in again.")`; a three-part JWT with `aud="blyzk-run"` → `for_run`; with `aud="rca-api"` → legacy stream principal (plant routes only, removed in Task 16); anything else → `for_session`; None → `Unauthorized`. `def require(permission: Permission | None = None, *, allow_run: bool = False, allow_password_change: bool = False)` → a dependency returning `Principal`; refuses `must_change_password` with `PasswordChangeRequired("Change your password first.")` unless allowed, run principals with `Forbidden("Not available to background runs.", code="run_not_allowed")` unless `allow_run`, missing permission with `Forbidden("You don't have access to this.")`. The returned callable carries `required_permission` and `require_marker = True`. `PrincipalDep` stays as `Annotated[Principal, Depends(require_principal)]`.
  - `create_app(..., principals: PrincipalSource | None = None)`; default is a source that finds nothing until Task 4 wires the auth service.
  - `WriterLock(engine, key: int = DETECT_LOCK_KEY)`.
  - `tests/helpers.py`: `StaticPrincipals(sessions: dict[str, Principal], runs: dict[str, Principal] = {})` implementing `PrincipalSource`; `async def assert_not_found_for_bad_ids(client, method: str, path_template: str, headers: dict, foreign_id: str) -> None` (checks `not-a-uuid` and `foreign_id` → 404 with `code == "not_found"`).
  - `tests/conftest.py`: `build_app` injects `StaticPrincipals`; fixture `session_auth(role="operator")` → headers for a fake session token.

- [ ] **Step 1: Write failing tests.**
  - `test_errors.py`: `test_domain_error_body` (raise `Conflict("You've already picked a design for this widget.")` in a route → 409 `{"detail": …, "code": "conflict"}`); `test_http_exception_gets_a_code` (404 → `code == "not_found"`); `test_validation_error_body` (422, `code == "invalid_request"`, `detail` is a str).
  - `test_paging.py`: `keyset_page([5,4,3], 2, lambda r: r) == ([5,4], 4)`; `keyset_page([5,4], 2, …) == ([5,4], None)`.
  - `test_security.py`: `test_verifies_a_hash_made_by_node` (fixture `scrypt_vector.json` = `{"password": "correct horse battery", "hash": "<hashPassword output>"}`, generated once with `node -e` importing `lib/auth/password.ts`; `verify_password` true, wrong password false); `test_hash_format` (6 `$` parts, `N=32768`, salt 16 bytes, key 64 bytes); `test_malformed_hashes_are_false` (`""`, `"scrypt$1$2"`, `"bcrypt$…"`); `test_password_problem` exact strings; `test_generated_password_alphabet_and_length`; `test_session_token_is_43_chars_base64url`; `test_hash_token_is_sha256_hex`; `test_run_token_round_trip`, `test_run_token_expired_rejected`, `test_stream_token_is_not_a_run_token` (`verify_run_token(sign_token(...))` raises).
  - `test_permissions.py`: `test_role_table_matches_the_spec` (exact sets per role as in the table); `test_unknown_role_has_no_permissions`.
  - `test_principal.py`: missing bearer → 401 `"Please sign in again."`; session principal reaches a `require(Permission.AGENTS_USE)` route; `must_change_password` → 403 `password_change_required` except on an `allow_password_change=True` route; run principal → 403 `run_not_allowed` unless `allow_run=True`; operator on a `require(Permission.USERS_MANAGE)` route → 403; legacy JWT still reaches plant routes.
  - `test_route_permissions.py::test_every_route_declares_a_permission_or_is_public`: walk `app.routes` (APIRoute), assert each dependant tree contains a `require_marker` callable unless `path in PUBLIC_PATHS = {"/v1/health", "/v1/ready", "/v1/auth/sign-in", "/v1/auth/setup-status"}`; WebSocket routes excluded (they check `?token=`).
- [ ] **Step 2: Run** `uv run pytest tests/unit -q` → FAIL.
- [ ] **Step 3: Implement** the signatures above; plant routers switch from `Depends(require_principal)` to `require(Permission.PLANT_READ)` (incidents read routes `INCIDENTS_READ`, dismiss `INCIDENTS_DISMISS`) so the route test passes; `install_error_handlers` in `create_app`. Update plant unit tests that compare whole error bodies to expect the added `code`.
- [ ] **Step 4: Run** V-PY, V-CONTRACT (security scheme unchanged; only error schema notes may change) → PASS.

---

### Task 4: Auth domain, typed client, Next.js session switch

**Files:**
- Create: `src/rca/domains/__init__.py`, `src/rca/domains/auth/{__init__,router,schemas,service,repository}.py`, `tests/integration/conftest.py` additions, `tests/integration/test_auth_api.py`, `lib/api/client.ts`, `lib/api/client.test.ts`, `lib/api/auth.ts`
- Modify: `src/rca/api/app.py` (mount router, default `principals = AuthPrincipalSource(engine)`), `tests/unit/test_openapi.py`, `package.json` (`rca:types` → `-o lib/api/types.ts`), `lib/session.ts`, `proxy.ts`, `lib/setup/status.ts` (`isAppConfigured` = `RCA_API_URL` set), `app/(auth)/actions.ts`, `app/change-password/actions.ts`, `lib/rca/client.ts` and every importer of `lib/rca/api-types` (now `lib/api/types`), `CLAUDE.md`
- Delete: `lib/auth/sessions.ts`, `lib/auth/tokens.ts`, `lib/auth/tokens.test.ts`, `lib/rca/api-types.ts`

**Interfaces:**
- Consumes: Task 3 `security`, `errors`, `require`, `PrincipalSource`.
- Produces (Python):
  - Endpoints (tag `auth`): `POST /v1/auth/sign-in` (public) body `SignInIn{email, password}` → `SignInOut{token, expiresAt, mustChangePassword}`; errors 401 `bad_credentials` "Email or password is incorrect." and 423 `locked` "Too many attempts. Try again in a few minutes.". `POST /v1/auth/sign-out` (`require(allow_password_change=True)`) → 204, deletes the caller's session. `GET /v1/auth/session` (same) → `SessionOut{user: UserOut{id,email,name,image,role,mustChangePassword}, permissions: list[str], expiresAt}`. `POST /v1/auth/change-password` (same) body `{current, next}` → 204; errors 400 `wrong_password` "Your current password is incorrect.", 400 `weak_password` (password_problem text), 400 `same_password` "Choose a password you haven't used here."; revokes the user's other sessions.
  - `repository.py`: `find_user_by_email(conn, email) -> Row | None`, `register_failed_sign_in(conn, user_id) -> datetime | None` (the atomic CASE: +1, at 5 → 0 and `locked_until = now() + 15 min`, RETURNING `locked_until`), `mark_signed_in(conn, user_id) -> bool` (UPDATE … WHERE `locked_until IS NULL OR locked_until <= now()` resetting counter, `last_sign_in_at`), `create_session(conn, user_id, token_hash, expires_at) -> None` (also deletes the user's expired sessions), `find_session(conn, token_hash, now) -> Row | None` (sessions ⋈ users, not disabled, not expired), `slide_session(conn, session_id, expires_at) -> None`, `delete_session(conn, token_hash) -> None`, `revoke_sessions(conn, user_id, except_session_id: str | None = None) -> None`, `password_hash(conn, user_id) -> str | None`, `set_password(conn, user_id, password_hash, *, must_change: bool) -> None`, `is_user_active(conn, user_id) -> bool`, `user_principal_row(conn, user_id) -> Row | None`.
  - `service.py`: constants `SESSION_DAYS = 7`, `MAX_FAILED_SIGN_INS = 5`, `LOCK_MINUTES = 15`; `normalize_email(raw) -> str`; `sign_in(engine, email, password) -> SignInOut` (dummy-hash verify for unknown email; locked → `Locked`; wrong → counter, `Locked` if the returned lock is in the future else `Unauthorized(code="bad_credentials")`; disabled → `bad_credentials`; `mark_signed_in` false → `Locked`); `sign_out(engine, principal)`; `change_password(engine, principal, current, next)`; `class AuthPrincipalSource(PrincipalSource)` (slides when less than 3.5 days are left; run principal requires the user active and carries `task_id`/`agent_id`, `kind="run"`).
  - Integration fixtures (`tests/integration/conftest.py`): `api_engine` (blyzk_api engine; owner `TRUNCATE` of all `public` app tables with `CASCADE` before each test), `api_client(api_engine)` → `httpx.AsyncClient` over `create_app(settings(TWIN_ENABLED=False, RCA_SHARED_SECRET="x"*32), engine=api_engine)`, `make_user(*, role="operator", email=None, password="correct horse", must_change_password=False, disabled=False) -> dict` (inserts via `security.hash_password`), `login(user) -> dict[str,str]` (bearer headers via `POST /v1/auth/sign-in`).
- Produces (TypeScript):
  - `lib/api/client.ts`: `type ApiAuth = { bearer: string }`; `type ApiFailure = { ok: false; status: number; code: string; detail: string }`; `type ApiResult<T> = { ok: true; data: T } | ApiFailure`; `api<M extends "get"|"post"|"patch"|"put"|"delete", P extends PathsFor<M>>(auth: ApiAuth | null, method: M, path: P, init?: { params?: PathParams<P, M>; query?: QueryOf<P, M>; body?: BodyOf<P, M>; timeoutMs?: number }): Promise<ApiResult<ResponseOf<P, M>>>` (types derived from `paths` in `./types.ts`; `{name}` placeholders substituted with `encodeURIComponent`; default timeout 10 000 ms; `cache: "no-store"`; JSON body; 204 → `data: undefined`); network error, timeout or missing `RCA_API_URL` → `{ ok:false, status:503, code:"unreachable", detail:"The service isn't reachable." }`; unreadable error body → `code: "http_<status>"`, `detail: "Something went wrong. Try again."`. `class ApiError extends Error { status; code; detail }`; `expectOk<T>(r: ApiResult<T>): T` throws `ApiError`. Server-only header comment as in `lib/rca/client.ts`; only relative/type imports so `node --test` can load it.
  - `lib/api/auth.ts`: `type AuthUser = { id; email; name; image: string | null; role: "operator" | "engineer" | "admin"; mustChangePassword: boolean; permissions: string[] }`; `signIn(email, password)`, `signOut(auth)`, `fetchSession(auth): Promise<ApiResult<{ user: AuthUser; expiresAt: string }>>`, `changePassword(auth, current, next)`.
  - `lib/session.ts` keeps `setSessionCookie`, `clearSessionCookie`, `getSessionAllowingPasswordChange`, `getSession`, `requireUser`, `requireAdmin` (now: `user.permissions.includes("users.manage")` else `notFound()`), and adds `getApiAuth = cache(async (): Promise<ApiAuth | null>)` (cookie → `{ bearer }`) and `requireApiAuth(): Promise<ApiAuth>` (redirects like `requireUser`). `AuthUser` re-exported from `lib/api/auth.ts`.

- [ ] **Step 1: Write failing tests.**
  - `test_auth_api.py`: `test_sign_in_returns_a_token_and_stores_only_its_hash` (sessions.id == sha256(token)); `test_sign_in_is_case_and_space_insensitive`; `test_unknown_email_and_wrong_password_give_the_same_error`; `test_five_failures_lock_for_15_minutes` (5th → 423; correct password while locked → 423); `test_concurrent_failures_count_atomically` (`asyncio.gather` of 5 wrong → user locked, counter 0); `test_disabled_user_gets_bad_credentials`; `test_sign_in_deletes_expired_sessions`; `test_session_endpoint_slides_when_less_than_half_left` (set `expires_at = now()+3 days` → after GET ≈ now+7 days); `test_expired_or_disabled_session_is_401`; `test_must_change_password_is_limited` (GET `/v1/auth/session` 200; any `agents.use` route 403 `password_change_required`); `test_change_password_revokes_other_sessions_only`; `test_change_password_errors` (exact detail strings); `test_sign_out_deletes_the_session`; `test_run_token_for_disabled_user_is_401`.
  - `lib/api/client.test.ts` (node:test, `mock.method(globalThis, "fetch")`): `substitutes path params and query`, `sends the bearer`, `maps {detail, code} errors`, `maps network failures and timeouts to 503 unreachable`, `missing RCA_API_URL is 503 unreachable`, `204 gives undefined data`.
- [ ] **Step 2: Run** V-PY/V-INT and `npm test` → FAIL.
- [ ] **Step 3: Implement** Python domain, then Next: `signInAction` calls `signIn` (401 → "Email or password is incorrect.", 423 → "Too many attempts. Try again in a few minutes.", 503 → "The service isn't reachable. Try again.", keeps `email` in state), sets the cookie with `expiresAt`, redirects as today; `signOutAction` calls `signOut` then clears the cookie; `changePasswordAction` keeps the form checks (`next !== confirm` stays in TS), calls `changePassword`, maps codes to today's texts. `getSessionAllowingPasswordChange` = `fetchSession(getApiAuth())`, 401 → null, other failures throw `ApiError`. `proxy.ts`: gate is `RCA_API_URL`; cookie refresh unchanged (it remains the 7-day sliding refresh of the browser cookie; FastAPI slides the DB expiry). Delete the session/token modules; keep `lib/auth/password.ts`/`policy.ts` (still used by user actions until Task 5).
- [ ] **Step 4: Run** V-PY, V-INT, V-CONTRACT, V-TS → PASS (test_openapi path set adds the four auth paths).
- [ ] **Step 5: E2E:** sign in (correct, wrong ×5 → lock message), forced password change for a reset user, sign out; with `docker compose stop rca-api` the sign-in page shows "The service isn't reachable. Try again."; plant pages still load (legacy JWT path).

---

### Task 5: Users domain, roles migration, `create-admin` CLI, sign-in hint

**Files:**
- Create: `src/rca/domains/users/{__init__,router,schemas,service,repository}.py`, `src/rca/cli.py`, `alembic/versions/0006_roles.py`, `tests/integration/test_users_api.py`, `tests/unit/test_cli.py`, `lib/api/users.ts`, `lib/agent-runtime/browser/cleanup.ts`
- Modify: `src/rca/domains/auth/router.py` (+ `GET /v1/auth/setup-status`), `src/rca/core/auth.py` (drop `member`), `app/dashboard/(workspace)/settings/users/actions.ts`, `app/dashboard/(workspace)/settings/users/page.tsx`, `app/dashboard/(workspace)/layout.tsx` (user name/image from the session), `app/(auth)/sign-in/page.tsx`, `components/auth/auth-form.tsx` (hint text), `components/settings/users-table.tsx` + `add-user-dialog.tsx` (role options/labels Operator/Engineer/Admin), `lib/auth/delete-user.ts`, `db/schema.ts` (role type + default), `package.json` (remove `create-admin` script), `tests/integration/test_schemas.py` (heads `{"0004","0006"}`), `test_openapi.py`, `CLAUDE.md`, READMEs
- Delete: `scripts/create-admin.ts`, `lib/auth/users.ts`, `lib/auth/password.ts`, `lib/auth/password.test.ts`, `lib/auth/policy.ts`, `lib/auth/policy.test.ts` (all of it now lives in FastAPI; grep for leftover importers)

**Interfaces:**
- Consumes: Task 4 auth repository (`revoke_sessions`, `set_password`), `security`.
- Produces:
  - `0006_roles` (`down_revision="0005"`): `users.role` default `'operator'`, CHECK `users_role_check` in `('operator','engineer','admin')`; `app_tables.users` matches.
  - Endpoints (tag `users`, `require(Permission.USERS_MANAGE)`): `GET /v1/users` → `list[UserAdminOut{id,name,email,role,disabled,mustChangePassword,createdAt,lastSignInAt}]` (oldest first); `POST /v1/users` `{name,email,role,password}` → 201 (`mustChangePassword` true; 409 `email_taken` "An account with this email already exists."; 400 for "Enter a name.", "Enter a valid email address.", password_problem); `POST /v1/users/{id}/reset-password` `{password}` → 204 (hash, must change, counter/lock cleared, sessions revoked); `PATCH /v1/users/{id}` `{role}` → 204 (sessions revoked on change); `POST /v1/users/{id}/disable` `{intent: "disable"|"delete"}` → `UserCleanup{browsers: list[{agentId, contextId, sessionId}]}` (sets `disabled_at`, revokes sessions); `POST /v1/users/{id}/enable` → 204; `DELETE /v1/users/{id}` → 204, 409 `not_disabled` "Disable the account first." when `disabled_at` is null. Refusals with today's texts (404 `not_found` "That user no longer exists.", 400 `self_change` "You can't remove your own admin access." / "You can't disable your own account." / "You can't delete your own account.", 400 `last_admin` "There must be at least one active admin.").
  - `GET /v1/auth/setup-status` (public) → `{hasAdmin: bool}` (an active admin exists).
  - `service.check_user_change(actor_id, target, change, active_admins) -> str | None` (port of `checkUserChange`); the count and the update run in one transaction holding `SELECT … FROM users WHERE role='admin' AND disabled_at IS NULL FOR UPDATE` (closes today's TOCTOU).
  - `rca.cli`: `python -m rca.cli create-admin --email E --name N [--password P]` creates an admin (prints the generated password when omitted) or, for an existing email, promotes it after a y/N prompt (`--yes` skips), revokes its sessions; exit code 1 with a message on a bad password/email. Uses `get_settings().RCA_DATABASE_URL` (`blyzk_api`).
  - `lib/api/users.ts`: `listUsers`, `createUser`, `resetPassword`, `setRole`, `disableUser(auth, id, intent)`, `enableUser`, `deleteUserRow`, `getSetupStatus()`; `lib/auth/delete-user.ts`: `deleteUser(auth: ApiAuth, userId: string): Promise<{ warnings: string[] }>` = disable(intent "delete") → `forgetBrowser` for each browser (warning "Couldn't remove a cloud browser login.") → `disconnectAllApps(userId)` (warning "Couldn't remove their connected apps.") → `deleteUserRow` (runs even when cleanup failed).
  - `lib/agent-runtime/browser/cleanup.ts`: `forgetBrowser(browser: { contextId: string; sessionId: string | null }): Promise<boolean>` — Browserbase only: release a live session (`sessions.update(id, { status: "REQUEST_RELEASE" })`, skip `"starting"`), delete the context with one retry after 1 s (logic moved from `lib/agents-delete.ts`, which then imports it).
  - `GET /v1/users/generated-password` (`users.manage`) → `{password}` from `security.generate_password()`; `generatePasswordAction` calls it, so password generation exists once (Python).

- [ ] **Step 1: Write failing tests.** `test_users_api.py`: `test_admin_only` (operator → 403 for every users route); `test_create_list_reset_role_enable` (happy path, exact fields); `test_email_taken_is_409`; `test_self_protection_messages` (three exact strings); `test_last_active_admin_cannot_be_demoted_or_disabled`; `test_concurrent_demotions_keep_one_admin` (two admins demote each other via `asyncio.gather` → exactly one succeeds); `test_delete_is_two_step` (DELETE before disable → 409 `not_disabled`; disable returns the agent browsers seeded in `agent_browsers`; DELETE cascades agents); `test_malformed_and_foreign_ids_are_404`; `test_member_role_is_rejected` (422/400 on create); `test_setup_status`; `test_generated_password_shape` (16 chars, the alphabet). `test_cli.py` (unit, with `create_app`-free calls into `rca.cli.main(argv)` against a monkeypatched service): `test_prints_generated_password`, `test_existing_email_needs_confirmation`. Smoke entries for every users repository function. `test_schemas.py` heads updated.
- [ ] **Step 2: Run** V-PY, V-INT → FAIL.
- [ ] **Step 3: Implement.** Users page reads `listUsers`; actions call the API and keep `{ ok, warnings, password }` results and `revalidatePath`; sign-in page: `noAccountsYet = !(await getSetupStatus()).hasAdmin`; the hint reads "No admin yet. Run `docker compose exec rca-api python -m rca.cli create-admin --email … --name …` (it prints a password)." Workspace layout uses `requireUser()`'s `name`/`image` (drop its Drizzle query).
- [ ] **Step 4: Run** V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** `docker compose run --rm migrate` → `0006`; `docker compose exec rca-api python -m rca.cli create-admin --email a@x.dev --name Ada` prints a password; sign in, change password, add an operator, reset, demote/promote, disable/enable, delete one with an agent (warnings shown if Browserbase is unset).

---

### Task 6: Dashboards domain

**Files:**
- Create: `src/rca/domains/dashboards/{…}.py`, `tests/integration/test_dashboards_api.py`, `lib/api/dashboards.ts`
- Modify: `lib/dashboards.ts` (cookie helpers + `getActiveDashboard` over the API), `app/dashboard/create/actions.ts`, `app/dashboard/actions.ts` (`selectDashboardAction`), `app/api/dashboards/[dashboardId]/appearance/route.ts`, `lib/widgets/store.ts` (remove `setDashboardAppearance`), `test_openapi.py`, `CLAUDE.md`

**Interfaces:**
- Produces: `GET /v1/dashboards` → `list[DashboardOut{id,name,icon,color,template,appearance,createdAt,updatedAt}]` oldest first; `POST /v1/dashboards` `{name,icon,color,template}` → 201 `DashboardOut` (400 "Please give your dashboard a name.", "Name must be 40 characters or fewer." — use `DASHBOARD_NAME_MAX` from `lib/dashboard-options.ts`; icon/color/template must match `^[a-z0-9-]{1,40}$` — the key catalogs stay TS display lists, checked by the action as today); `PATCH /v1/dashboards/{id}/appearance` `{appearance: DashboardAppearance | null}` → 204 (404 "This dashboard no longer exists."). `schemas.DashboardAppearance` mirrors `dashboardAppearanceSchema` in `lib/widgets/appearance.ts` field-for-field. All `require(Permission.AGENTS_USE)`.
- `lib/api/dashboards.ts`: `listDashboards(auth)`, `createDashboard(auth, input)`, `setDashboardAppearance(auth, id, appearance)`. `lib/dashboards.ts`: `getUserDashboards = cache((auth) => …)`, `getUserDashboard`, `getActiveDashboard(auth)`, `ACTIVE_DASHBOARD_COOKIE`, `setActiveDashboardCookie` (signatures take `auth: ApiAuth` instead of `userId`; update callers).

- [ ] **Step 1: Failing tests:** `test_list_is_owner_scoped_oldest_first`, `test_create_validates_name`, `test_appearance_set_and_reset_to_null`, `test_appearance_round_trips_unchanged`, `test_malformed_and_foreign_ids_are_404`; smoke entries.
- [ ] **Step 2: Run** V-INT → FAIL. **Step 3: Implement.** **Step 4: Run** V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** create a dashboard (redirect + active cookie), switch dashboards in the sidebar, change background/pattern in Customize, reload → kept.

---

### Task 7: Agents domain

**Files:**
- Create: `src/rca/domains/agents/{…}.py`, `tests/integration/test_agents_api.py`, `lib/api/agents.ts`
- Modify: `app/dashboard/actions.ts` (create/update/delete), every importer of `lib/agents.ts` (pages, routes, `lib/widgets/refresh.ts`, `lib/schedules/service.ts`), `test_openapi.py`, `CLAUDE.md`
- Delete: `lib/agents.ts`, `lib/agents-delete.ts`, and the three CloudHike-signed routes `app/api/jobs/agent-tasks/route.ts`, `app/api/jobs/widget-refresh/route.ts`, `app/api/jobs/scheduled-task/route.ts` (unreachable on the pilot: CloudHike Jobs needs a public https URL, so `areJobsAvailable()` is false and nothing calls them; `/api/jobs/agent-tasks` returns re-signed in Task 12)

**Interfaces:**
- Produces: `GET /v1/agents` → `list[AgentOut{id,userId,name,avatar,color,instructions,createdAt,updatedAt}]` newest first; `GET /v1/agents/{id}` (`allow_run=True`; a run principal only for its own `agent_id`); `POST /v1/agents` `{name,avatar,color,instructions?}` → 201 (400 "Please give your agent a name.", "Name must be N characters or fewer.", "Instructions must be N characters or fewer." with `AGENT_NAME_MAX`/`AGENT_INSTRUCTIONS_MAX` from `lib/agent-options.ts`); `PATCH /v1/agents/{id}` `{name?,avatar?,instructions?}` (`""` clears instructions) → `AgentOut`; `DELETE /v1/agents/{id}` → `AgentDeleted{browser: {contextId, sessionId} | null}` read and deleted in one statement (`WITH b AS (SELECT …) DELETE … RETURNING`), 404 "This agent no longer exists.". Agent delete is one step (row first, then outside cleanup — today's order).
- `lib/api/agents.ts`: `getUserAgents = cache((auth: ApiAuth) => …)`, `getUserAgent(auth, id)` (calls `GET /v1/agents/{id}`; 404 → `undefined`), `createAgent`, `updateAgent`, `deleteAgent(auth, id): Promise<{ ok: boolean; browserForgotten: boolean }>` (API delete then `forgetBrowser`). The Jobs schedule cleanup is dropped here: on the pilot Jobs are never available, so those ids are always empty.
- `startWidgetUpdate`, `runWidgetUpdate`, `catchUpWidgets` (`lib/widgets/refresh.ts`) and `startScheduleRun`, `runScheduledTask`, `getSchedulingView` (`lib/schedules/service.ts`) gain a leading `auth: ApiAuth` — the session of the request that starts them (widgets GET, "Update now", panel GET, "Run now") — because they look up the agent through the API.

- [ ] **Step 1: Failing tests:** `test_list_newest_first_and_owner_scoped`, `test_create_update_validation_messages`, `test_delete_returns_browser_and_cascades` (messages/widgets/schedules/tasks/approvals/browser rows gone; `ai_usage` rows stay), `test_run_token_reads_only_its_agent`, `test_malformed_and_foreign_ids_are_404`; smoke entries.
- [ ] **Step 2–4:** Run V-INT → FAIL; implement; V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** create, rename, change avatar, edit instructions, delete an agent from the sidebar; agent page 404 for a foreign id.

---

### Task 8: Messages and approvals domain

**Files:**
- Create: `src/rca/domains/messages/{…}.py`, `tests/integration/test_messages_api.py`, `lib/api/messages.ts`, `lib/agent-runtime/history.ts`, `lib/agent-runtime/history.test.ts`
- Modify: `app/api/agents/[agentId]/chat/route.ts`, `app/api/agents/[agentId]/messages/route.ts`, `app/api/agents/[agentId]/apps/approve/route.ts`, `app/api/widgets/[widgetId]/select/route.ts`, `app/api/widgets/[widgetId]/schedule/route.ts`, `lib/schedules/service.ts` (`saveAgentReply` import), `lib/agent-tasks.ts` (`saveTaskMessage` import), `lib/agent-runtime/apps/approval.ts`, `lib/agent-runtime/tools/apps.ts`, `lib/agent-runtime/protocol.ts` (`AppApproval.expiresAt`), `test_openapi.py`, `CLAUDE.md`
- Delete: `lib/agent-messages.ts`

**Interfaces:**
- Produces:
  - `schemas.py`: `ChatCard` discriminated union on `kind` (`connect`, `approval`, `result`, `widget_offer`, `widget_designs`, `schedule`) mirroring `lib/agent-runtime/protocol.ts`; nested payloads with `extra="allow"` where today's TS reads legacy fields (`WidgetProposal.cadence`, design `layouts`/`medium`); `AppApproval.expiresAt: str` (ISO). `MessageIn{role, content, display?, attachments, steps, logins, cards, workLog?, failed, touchedPrivateData}`; `MessageView` = today's `ChatMessageView`; `MessagePage{messages, nextCursor}`; `ModelContext{messages: list[ModelRow{role,content,attachments,cards,workLog,failed}], priorPrivateData: bool}`.
  - Endpoints (`agents.use`; owner via the agent): `GET /v1/agents/{id}/messages?before=<seq>&limit=10` (limit max 50) → `MessagePage` with outcomes: approvals answered (`decision`, `ok`, `message`) → outcome and `token: ""`; unanswered with `expiresAt` in the past → `{status:"expired"}` and `token: ""`; widget proposal outcomes (`added` with `chosen`, or `gone`) and schedule card outcomes (`confirmed`/`declined`/`gone`, task target only) read in `messages/repository.py` from `widgets`/`agent_schedules`; `workLog` never returned. `POST /v1/agents/{id}/messages` `{items: list[MessageIn]}` (1–2 items) → 204. `GET /v1/agents/{id}/model-context` → latest 50 non-failed rows newest first + `priorPrivateData` over the latest 50 rows. `DELETE /v1/agents/{id}/messages` → `{deleted: int}`. `POST /v1/agents/{id}/approvals/{cardId}/claim` `{decision}` → 204, 409 `already_answered` "You've already answered this request." (`INSERT … ON CONFLICT DO NOTHING RETURNING`). `POST /v1/agents/{id}/approvals/{cardId}/result` `{ok, message}` → 204.
  - `lib/approval.ts` change: `sealApproval(approved): { token: string; expiresAt: string }`; the `app_approval` event and card carry `expiresAt`. `openApproval` unchanged (Node still opens the token when answered).
  - `lib/api/messages.ts`: `saveUserMessage(auth, agentId, msg)`, `saveAgentReply(auth, agentId, reply: ReplyParts, failure?: string)` (builds the 1–2 items exactly as today's `saveAgentReply`), `getMessagePage(auth, agentId, before?)`, `getModelContext(auth, agentId)`, `clearConversation(auth, agentId)`, `claimApproval(auth, agentId, cardId, decision): Promise<boolean>`, `recordApprovalResult(auth, agentId, cardId, result)`.
  - `lib/agent-runtime/history.ts`: `buildModelHistory(rows: ModelRow[]): AgentChatMessage[]` — today's `getModelHistory` body (50 / 200 000 / 40 000 chars, 3 work logs, `cardAsText` with `describeRule`, leading agent turns dropped), pure; `getModelHistory`'s callers use `buildModelHistory((await getModelContext(...)).messages)`.
  - `saveTaskMessage` callers keep working through `saveAgentReply`-style items until Task 12 moves the message into `finish`.

- [ ] **Step 1: Failing tests:** `test_page_of_ten_and_cursor` (25 rows → 10 newest ascending, `nextCursor` = seq of the first; `before` pages back; last page `nextCursor` null); `test_page_is_owner_scoped`; `test_answered_and_expired_cards_lose_their_token`; `test_unexpired_unanswered_card_keeps_token`; `test_widget_and_schedule_outcomes`; `test_message_cards_round_trip_unchanged` (POST a card set incl. legacy `cadence`, a design with `layouts.medium`, absent optional fields → GET returns identical JSON, no added nulls); `test_claim_is_single_use` (two concurrent claims → one 204, one 409); `test_model_context_excludes_failed_and_reports_private_data`; `test_clear_deletes_messages_keeps_approvals`; `test_malformed_and_foreign_ids_are_404`; smoke entries. `history.test.ts`: `keeps the newest within 200k chars`, `drops leading agent turns`, `adds result cards as text`, `adds at most 3 work logs from replies that waited`.
- [ ] **Step 2–4:** Run → FAIL; implement (routes pass the session `ApiAuth`); V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** chat with streaming, reload history, "Load more", New chat, an approval card (approve once; second click → "You've already answered this request."); a card left 31 min shows expired.

---

### Task 9: Usage domain

**Files:**
- Create: `src/rca/domains/usage/{…}.py`, `tests/integration/test_usage_api.py`, `lib/api/usage.ts`
- Modify: `lib/agent-runtime/run.ts` (`recordUsage` import + auth), `app/dashboard/(workspace)/settings/usage/page.tsx`, `lib/usage/store.ts` → keep only `USAGE_RANGES`, `UsageRange`, `parseUsageRange`, `UsageReport` type (rename file `lib/usage/report.ts`), `test_openapi.py`, `CLAUDE.md`

**Interfaces:**
- Produces: `POST /v1/usage` (`agents.use`, `allow_run=True`) `{runId, agentId, source, entries: [{kind, model, requests, inputTokens, outputTokens, cachedTokens, reasoningTokens}]}` → 204 (empty entries → 204, nothing written; a run principal may only record for its own `agent_id`); `GET /v1/usage/report?days=7|30|90&user_id=` → `UsageReport` exactly as today's TS type (UTC days via `to_char(created_at AT TIME ZONE 'UTC','YYYY-MM-DD')`, gap-free `daily`, "Deleted agent" for missing agents, activity counts); `user_id` other than the caller requires `usage.read_all` (else 403). Invalid `days` → 30 (today's `parseUsageRange`).
- `lib/api/usage.ts`: `recordUsage(auth, run, entries): Promise<void>` (swallows failures with the same log line), `getUsageReport(auth, days)`.

- [ ] **Step 1: Failing tests:** `test_report_totals_daily_and_breakdowns` (seeded rows across 3 UTC days incl. one at 23:59 UTC; 7-day daily has 7 entries); `test_deleted_agent_name`; `test_activity_counts`; `test_other_user_needs_usage_read_all`; `test_run_token_records_only_its_agent`; smoke entries.
- [ ] **Step 2–4:** Run → FAIL; implement; V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** run one chat; Usage page ranges 7/30/90 show it.

---

### Task 10: Browsers domain (lease state)

**Files:**
- Create: `src/rca/domains/browsers/{…}.py`, `tests/integration/test_browsers_api.py`, `lib/api/browsers.ts`
- Modify: `lib/agent-runtime/browser/lease.ts` (Browserbase calls stay; every DB call goes through `lib/api/browsers.ts`; functions gain `auth: ApiAuth`), `lib/agent-runtime/browser/run.ts`, `lib/agent-runtime/run.ts`, `lib/agent-runtime/tools/index.ts` (`AgentToolContext` gains `auth`), `app/api/agents/[agentId]/browser/route.ts`, `app/api/agents/[agentId]/browser/login/route.ts`, every `streamAgentReply` caller, `test_openapi.py`, `CLAUDE.md`

**Interfaces:**
- Produces (all under `/v1/agents/{id}/browser`, `agents.use`, `allow_run=True` except sign-out; a run principal only for its own agent):
  - `GET …/browser` → `BrowserStateOut{contextId: str | None, signedInHosts, sessionId, sessionKind, liveViewUrl, currentUrl, leaseExpiresAt, lastSessionEndedAt, open: bool}` (`open` = session set, not `"starting"`, lease in the future).
  - `POST …/browser` `{contextId}` → `{created: bool, state: BrowserStateOut}` (`INSERT … ON CONFLICT DO NOTHING RETURNING`; the loser deletes its own context in Node).
  - `POST …/browser/lease` `{kind: "agent"|"login", held: str | None}` → 204; compare-and-set to `session_id='starting'`, 60-s lease, clears live view/current URL; 409 `browser_busy` "This agent's browser is being used by another task. Try again when it finishes.".
  - `PUT …/browser/lease` `{sessionId, liveViewUrl, timeoutSeconds}` → 204 (`WHERE session_id = 'starting'`).
  - `POST …/browser/lease/abort` → 204 (clear `WHERE session_id='starting'`); `POST …/browser/lease/release` `{sessionId}` → 204 (clear + `last_session_ended_at = now()` `WHERE session_id = :id`).
  - `POST …/browser/current-url` `{sessionId, url}` → 204; `POST …/browser/hosts` `{host}` → 204 (`array_append` only when absent; host computed by `registrableHost` in Node).
  - `DELETE …/browser` (no run) → `{contextId: str | None}`; 409 `browser_in_use` "The browser is in use. Try again when it finishes.".
- `lib/api/browsers.ts`: one function per endpoint (`getBrowserState`, `createBrowserRow`, `leaseBrowser`, `confirmLease`, `abortLease`, `releaseLease`, `saveCurrentUrl` (fire-and-forget), `addSignedInHost`, `signOutRow`). `lease.ts` keeps `openSession(auth, owner, kind, timeoutSeconds)`, `closeSession(auth, agentId, sessionId)`, `getSavedLoginHosts(auth, agentId)`, `signOutOfAllSites(auth, agentId)` with today's behaviour and messages.
- `AgentToolContext = { userId: string; agentId: string; auth: ApiAuth }`; `AgentRunOptions.auth: ApiAuth` (required).

- [ ] **Step 1: Failing tests:** `test_create_row_once` (two concurrent creates → one `created: true`); `test_lease_cas_one_winner` (concurrent `lease` with the same `held` → one 204, one 409); `test_confirm_abort_release`; `test_hosts_are_not_duplicated`; `test_sign_out_refused_while_leased_and_allowed_after_expiry`; `test_run_token_only_its_agent`; `test_malformed_and_foreign_ids_are_404`; smoke entries.
- [ ] **Step 2–4:** Run → FAIL; implement; V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E (Browserbase key set):** agent opens a page in chat (live view shows), browser sign-in dialog saves a host, "Sign out of all sites" works; with two tabs sending browser tasks the second gets the busy message.

---

### Task 11: Schedule rule port with shared vectors

**Files:**
- Create: `src/rca/domains/schedules/__init__.py`, `src/rca/domains/schedules/rule.py`, `src/rca/domains/schedules/schemas.py`, `services/rca-service/tests/fixtures/schedule_vectors.json`, `services/rca-service/tests/fixtures/make_schedule_vectors.ts` (run from the repo root: `node services/rca-service/tests/fixtures/make_schedule_vectors.ts`), `services/rca-service/tests/unit/test_schedule_rule.py`, `lib/schedules/rule.test.ts`
- Modify: `services/rca-service/pyproject.toml` + `uv.lock` (add `tzdata`), `lib/schedules/rule.ts` (value import of `isValidTimeZone` becomes relative `../widgets/format.ts` so `node --test` can load it; no behaviour change)

**Interfaces:**
- Produces (`rule.py`, Pydantic models in `domains/schedules/schemas.py` created here): `ScheduleRule` = discriminated union `Once{kind,date,time}`, `Interval{kind,minutes ∈ (15,30,60,120,360,720)}`, `Daily{kind,times (1–4 "HH:MM")}`, `Weekly{kind,days (1–7 of 0–6),time}`, `Monthly{kind,day 1–28,time}` (same regexes as `scheduleRuleSchema`); `normalize_rule(rule) -> ScheduleRule`; `spread(seed: str, range_: int) -> int` (iterate UTF-16 code units like `charCodeAt`); `crons_for(rule, seed) -> list[str]`; `next_run_after(rule, timezone: str, seed: str, after: datetime) -> datetime | None`; `rule_problem(rule, timezone, seed, now: datetime) -> str | None` (exact TS strings); `is_valid_timezone(tz) -> bool`; `default_widget_rule(seed) -> ScheduleRule`. Port the TS algorithm literally — `wall_clock`, the two-pass `from_wall_clock`, `expand`, `next_for_cron` scanning 0–366 days — rather than using `zoneinfo` fold rules, so DST results match.
- Vector file shape: `{"next_run_after": [{rule, timezone, seed, after, expected}], "rule_problem": [{rule, timezone, seed, now, expected}], "crons_for": [{rule, seed, expected}], "default_widget_rule": [{seed, expected}]}` (ISO-8601 UTC with `Z`; `expected: null` allowed). At least: every rule kind; Europe/Berlin spring-forward 2026-03-29 02:30 and fall-back 2026-10-25 02:30; America/New_York 2026-11-01 01:30; Asia/Kolkata (half-hour offset); a past `once`; a `once` > 365 days ahead; `2026-02-30`; an invalid zone; interval 15 across midnight; weekly with unsorted duplicate days; monthly day 28; seeds that are UUIDs. Generated from today's TS by the script above (commit the JSON).

- [ ] **Step 1: Failing tests:** `test_schedule_rule.py::test_vectors[...]` parametrized over every vector group → equal to `expected`; `rule.test.ts`: `every vector matches today's TS` (reads the same JSON).
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_schedule_rule.py -q` → FAIL (module missing); `npm test` → PASS (TS made the vectors).
- [ ] **Step 3: Implement `rule.py`.**
- [ ] **Step 4: Run** V-PY, `npm test`, `npx tsc --noEmit` → PASS.

---

### Task 12: Tasks domain, job dispatcher, `rca-jobs` worker, re-signed run route

**Files:**
- Create: `src/rca/domains/tasks/{…}.py`, `src/rca/domains/jobs/{__init__,dispatcher,service}.py` (no HTTP surface, so no router/schemas; its SQL lives in `tasks/repository.py`), `src/rca/workers/jobs.py`, `app/api/jobs/agent-tasks/route.ts`, `infra/env/jobs.env.example`, `tests/integration/test_tasks_api.py`, `tests/integration/test_jobs_worker.py`, `tests/unit/test_dispatcher.py`, `lib/api/tasks.ts`, `lib/jobs/signature.ts`, `lib/jobs/signature.test.ts`, `lib/jobs/run-task.ts`, `lib/jobs/run-chat-task.ts`
- Modify: `src/rca/core/settings.py`, `src/rca/api/app.py`, `src/rca/api/deps.py` (`Runtime.jobs`), `src/rca/core/lock.py` (`JOBS_LOCK_KEY = 0x4A4F4253`), `pyproject.toml` (`httpx` runtime dep), `docker-compose.yml` (service `rca-jobs`, `jobs.env` on rca-api/rca-jobs), `app/api/agents/[agentId]/tasks/route.ts`, `lib/agent-runtime/tools/background-task.ts`, `lib/agent-runtime/tools/index.ts` (tool always on in chat), `lib/widgets/refresh.ts` (`startWidgetUpdate`: claim queued only; `runWidgetUpdate` takes `WidgetForRun` and no longer writes `sync_error`), `lib/schedules/service.ts` (`startScheduleRun` claim queued only; `runScheduledTask` takes `ScheduleForRun`, no `refreshLinkedWidget`), `.env.example` (`JOBS_SIGNING_SECRET`, `JOBS_TIMEOUT_SECONDS`), `test_openapi.py`, READMEs, `CLAUDE.md`
- Delete: `lib/agent-tasks.ts`

**Interfaces:**
- Produces:
  - Settings: `JOBS_TARGET_URL: str | None = None`, `JOBS_SIGNING_SECRET: SecretStr | None = None` (≥ 32 chars when set), `JOBS_TIMEOUT_SECONDS: int = 300` (120–1800), `JOBS_POLL_SECONDS: int = 15`, `JOBS_MAX_RUNNING: int = 3`.
  - `tasks/repository.py`: `lock_agent_tasks(conn, agent_id) -> None` (`pg_advisory_xact_lock(hashtext(agent_id))`), `count_active_chat_tasks(conn, agent_id) -> int`, `insert_task(conn, values) -> Row`, `claim_task(conn, task_id) -> Row | None` (queued→running), `finish_task(conn, task_id, outcome) -> Row | None` (only from queued/running), `claim_widget_update(conn, widget_row) -> Row | None` (`INSERT … ON CONFLICT DO NOTHING RETURNING` + `widgets.last_run_at = now()`), `claim_schedule_run(conn, schedule_row) -> Row | None` (same + `due_since = now()`), `list_chat_tasks(conn, user_id, agent_id, limit) -> list[Row]`, `task_for_run(conn, task_id) -> TaskForRunRow`, `dead_running_tasks(conn, cutoff) -> list[Row]`, `queued_ready(conn, now, limit) -> list[Row]`, `mark_dispatched(conn, task_id) -> Row | None` (`dispatched_at=now()`, `dispatch_attempts+1` `WHERE status='queued'`), `count_running(conn) -> int`.
  - `tasks/service.py`: `MAX_ACTIVE_TASKS = 3`; `start_chat_task(runtime, principal, agent_id, title, prompt) -> TaskSummary` (`lock_agent_tasks`, count and insert in one transaction; 409 `limit_reached` "This agent already has the most background tasks it can run at once."; then `runtime.jobs.kick()`); `claim(runtime, principal, task_id) -> TaskForRun` (run principal must match `task_id`; disabled owner → finish failed "Skipped: this account is disabled." and 409 `user_disabled`; not queued → 409 `already_claimed`); `finish(runtime, principal, task_id, FinishIn) -> None` — in one transaction: finish; chat/schedule source → insert the chat message (`task_message_text`, port of `taskMessageText`, with `touched_private_data`); widget source error → `widgets.sync_error = "The last update couldn't get new data, so this may be out of date."`; schedule source success with an active `schedule.widget_id` whose `schedule_enabled` → `claim_widget_update` for it; then `kick()`. `end_dead_runs(engine, timeout_s) -> int`: running tasks with `coalesce(dispatched_at, created_at) < now − (timeout + 60 s)` → failed with "The task ran out of time or stopped before it finished." (chat), "The run ran out of time or stopped before it finished." (schedule), "The last update stopped before it finished, so this may be out of date." (widget, also set as `sync_error`).
  - Endpoints (tag `tasks`): `GET /v1/agents/{id}/tasks?limit=10` (pure read, chat source) → `list[TaskSummary{id,title,status,result,error,createdAt}]`; `POST /v1/agents/{id}/tasks` `{title,prompt}` → 201 `TaskSummary`; `POST /v1/tasks/{id}/claim` (`allow_run=True`) → `TaskForRun{task{id,agentId,userId,title,prompt,source,widgetId,scheduleId}, agent: AgentOut, widget: WidgetForRun | null{id,agentId,title,design,data,refreshBrief,privateData,privateBrief}, schedule: ScheduleForRun | null{id,agentId,title,brief,useBrowser,timezone,privateBrief,permissions,widgetId}}`; `POST /v1/tasks/{id}/finish` (`allow_run=True`) `FinishIn{result?: str, error?: str, usedBrowser, touchedPrivateData, actionsTaken: list[ActionTaken]}` (exactly one of result/error) → 204 (already finished → 204, idempotent).
  - `jobs/dispatcher.py`: `class JobDispatcher(Protocol): async def dispatch(self, task_id: str, run_token: str) -> bool`; `class LocalHttpDispatcher(JobDispatcher)` (`__init__(target_url: str, secret: str, timeout_s: float = 10)`; POST `{target_url}/api/jobs/agent-tasks`, body `{"taskId": …, "runToken": …}` compact JSON, header `x-blyzk-signature: t=<unix>,v1=<hex HMAC-SHA256(secret, f"{t}.{body}")>`; 2xx or 409 → True; anything else/network error → False); `class NullDispatcher` (logs `dispatch_disabled` once, returns False) when `JOBS_TARGET_URL` or the secret is unset.
  - `jobs/service.py`: `class JobsService(engine, dispatcher, settings)` with `async def dispatch_ready(self) -> int` (inside one transaction holding `pg_advisory_xact_lock(JOBS_DISPATCH_KEY = 0x4A4F4244)`: fail queued tasks with `dispatch_attempts >= 3` and `dispatched_at < now − 60 s` ("The background service couldn't be reached."), then pick `JOBS_MAX_RUNNING − running` queued tasks with `dispatched_at IS NULL OR dispatched_at < now − 60 s` oldest first, `mark_dispatched`; after commit, mint `sign_run_token(ttl_s = JOBS_TIMEOUT_SECONDS + 120)` and `dispatch` each), `def kick(self) -> None` (schedules `dispatch_ready` as a background task; never raises), `async def tick(self) -> None` (end_dead_runs → due work hooks → dispatch_ready). `due work hooks` is `list[Callable[[AsyncEngine, datetime], Awaitable[int]]]`, empty now; Tasks 14 and 16 register `claim_overdue_widgets` and `claim_due_schedules`.
  - `workers/jobs.py`: `python -m rca.workers.jobs` via `run_main`; holds `WriterLock(engine, JOBS_LOCK_KEY)` (second instance logs and waits); `tick()` every `JOBS_POLL_SECONDS`; one bad tick is logged and retried next interval.
  - Compose `rca-jobs`: same image/anchor (`blyzk_api` URL), `env_file` adds `infra/env/jobs.env` (`JOBS_SIGNING_SECRET`, `JOBS_TARGET_URL=http://host.docker.internal:3000` until Task 18), `extra_hosts: ["host.docker.internal:host-gateway"]`, depends on migrate; rca-api gets the same env file.
  - Next: `lib/jobs/signature.ts` `verifyJobSignature(rawBody: string, header: string | null, secret: string | undefined, now = Date.now()): boolean` (≤ 300 s skew, constant time); `lib/api/tasks.ts` `listTasks`, `startTask(auth, agentId, title, prompt): Promise<{ ok: true; id } | { ok: false; message }>`, `claimTask(auth, taskId)`, `finishTask(auth, taskId, outcome, details)`; `lib/jobs/run-task.ts` `runClaimedTask(auth: ApiAuth, claim: TaskForRun): Promise<void>` → `runChatTask` (`lib/jobs/run-chat-task.ts`, today's chat branch of the route), `runWidgetUpdate(auth, task, widget)`, `runScheduledTask(auth, task, schedule)`; every path ends in `finishTask`. Route `POST /api/jobs/agent-tasks`: verify `x-blyzk-signature` with `JOBS_SIGNING_SECRET` (401 "Bad signature."), parse `{taskId, runToken}` (400 "Bad request."), `claimTask({bearer: runToken}, taskId)` (409 → `200 {skipped: true}`), `after(() => runClaimedTask(...))`, return `202 {accepted: true}`. `maxDuration` stays.

- [ ] **Step 1: Failing tests.** `test_tasks_api.py`: `test_start_caps_three_active_chat_tasks` (4th → 409 exact message; `asyncio.gather` of 5 starts → exactly 3 created); `test_tasks_get_is_a_pure_read` (no row changes); `test_claim_once` (two concurrent claims → one 200, one 409 `already_claimed`); `test_claim_scoped_to_run_token_task`; `test_disabled_owner_claim_fails_the_task`; `test_finish_writes_chat_message_except_widget`; `test_widget_failure_sets_sync_error`; `test_schedule_success_queues_linked_widget_update`; `test_finish_is_idempotent`; `test_one_active_widget_update_and_schedule_run` (partial unique indexes hold); smoke entries. `test_jobs_worker.py`: `test_dead_running_tasks_are_failed_per_source`; `test_dispatch_respects_cap` (5 queued, 1 running, cap 3 → 2 dispatched); `test_redispatch_after_60s_then_fail_after_3` (fake clock via `now` param); `test_dispatch_marks_before_sending` (dispatcher sees `dispatch_attempts == 1`); `test_two_workers_one_lock`. `test_dispatcher.py` (httpx `MockTransport`): `test_signature_is_hmac_of_t_dot_body` (vector shared with `signature.test.ts`: fixed `t`, body, secret → expected `v1`), `test_409_counts_as_delivered`, `test_network_error_is_false`. `signature.test.ts`: `accepts the shared vector`, `rejects skew > 300 s`, `rejects tampered body`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `startWidgetUpdate`/`startScheduleRun` (still Drizzle) now only insert the queued task (their `after()` and CloudHike branches are deleted); the worker dispatches them within one poll. `background-task.ts` calls `startTask`; `areJobsAvailable` no longer gates it.
- [ ] **Step 4: Run** V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** set `infra/env/jobs.env` + `.env.local` `JOBS_SIGNING_SECRET`; `docker compose up -d rca-jobs`; in chat ask for a background task → task appears queued, then running, then its result lands in the chat; "Update now" on a widget runs within ~15 s; stop `npm run dev` mid-dispatch → re-dispatched after 60 s; logs show no errors.

---

### Task 13: Widgets domain — reads, customisation, layout, duplicate, delete

**Files:**
- Create: `src/rca/domains/widgets/{…}.py`, `tests/integration/test_widgets_api.py`, `lib/api/widgets.ts`
- Modify: `app/api/widgets/route.ts` (list via API; still calls `catchUpWidgets` until Task 14), `app/api/widgets/[widgetId]/route.ts`, `app/api/widgets/[widgetId]/duplicate/route.ts`, `app/api/dashboards/[dashboardId]/layout/route.ts`, `app/dashboard/(workspace)/page.tsx`, `lib/agent-runtime/run.ts` (`listWidgets`), `lib/widgets/store.ts` (remove the moved functions), `test_openapi.py`, `CLAUDE.md`

**Interfaces:**
- Produces:
  - `schemas.py`: `WidgetData`, `WidgetDesign` (`extra="allow"` for legacy `layouts`/`medium`), `WidgetBox{x,y,w,h}`, `WidgetAppearance` (mirrors `widgetAppearanceSchema`), `WidgetRecord` = today's TS `WidgetRecord` plus `nextRunAt: str | None` (computed with `rule.next_run_after(schedule, tz, id, now)` when the widget has `refreshBrief`, a schedule and is enabled); `WidgetDetail` (owner/run view: every column the tools read: `status`, `editsWidgetId`, `editFields`, `proposedDesigns`, `chosenDesign`, `refreshBrief`, `privateBrief`, `privateData`, `lastRunAt`, `createdAt`, …).
  - Endpoints (`agents.use`): `GET /v1/widgets?agent_id=&dashboard_id=` → `list[WidgetRecord]` (active, owner, newest first, `refreshing` from active tasks; no scope = all of the user's); `GET /v1/widgets/{id}` (`allow_run=True`, run principal only for widgets of its agent) → `WidgetDetail`; `PATCH /v1/widgets/{id}` `{size?, appearance? (null resets), locked?}` → `WidgetRecord` (404 "This widget no longer exists."); `DELETE /v1/widgets/{id}` → 204; `POST /v1/widgets/{id}/duplicate` `{layout: WidgetBox | null}` → `WidgetRecord` (409 `limit_reached` "This agent already has as many widgets as it can keep. Delete one first."; the count and insert in one transaction with the agent's widgets locked `FOR UPDATE`; `MAX_WIDGETS_PER_AGENT = 24`); `PUT /v1/dashboards/{id}/layout` `{items: [{id, box}]}` → 204 (one transaction; only the owner's active widgets on that dashboard; size from `size_for_box`, a port of `sizeForBox` — the only layout rule that writes).
  - `lib/api/widgets.ts`: `listWidgets(auth, scope)`, `getWidget(auth, id)`, `updateWidget`, `deleteWidget`, `duplicateWidget`, `saveLayout`.

- [ ] **Step 1: Failing tests:** `test_list_scopes_and_refreshing`, `test_patch_size_appearance_lock`, `test_duplicate_caps_at_24` (two concurrent duplicates at 23 → one 409), `test_layout_ignores_foreign_and_other_dashboard_ids`, `test_size_for_box_matches_ts` (table of boxes from `lib/widgets/layout.ts` → sizes), `test_run_token_reads_only_its_agents_widgets`, `test_malformed_and_foreign_ids_are_404`; smoke entries.
- [ ] **Step 2–4:** Run → FAIL; implement; V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** drag/resize widgets, reload → kept; size menu, customize drawer (style, reset), lock, duplicate, delete.

---

### Task 14: Widgets domain — proposals, select/edit, data, schedule, refresh, overdue

**Files:**
- Modify: `src/rca/domains/widgets/{…}.py`, `src/rca/domains/jobs/service.py` (register `claim_overdue_widgets`), `app/api/widgets/route.ts` (pure read), `app/api/widgets/[widgetId]/select/route.ts`, `app/api/widgets/[widgetId]/schedule/route.ts`, `app/api/widgets/[widgetId]/refresh/route.ts`, `lib/agent-runtime/tools/widgets.ts`, `lib/agent-runtime/wrap-up.ts`, `lib/jobs/run-task.ts`, `tests/integration/test_widgets_api.py`, `tests/integration/test_jobs_worker.py`, `test_openapi.py`, `CLAUDE.md`
- Create: `lib/widgets/run-update.ts` (`runWidgetUpdate`, `updatePrompt` moved from `refresh.ts`)
- Delete: `lib/widgets/refresh.ts`, `lib/widgets/edit.ts`, `lib/widgets/store.ts`

**Interfaces:**
- Consumes: Task 11 `rule`, Task 12 `tasks.service`/`JobsService.kick`, Task 13 schemas.
- Produces:
  - `POST /v1/agents/{id}/widget-proposals` `{title, subtitle, data, designs (1–4), schedule: ScheduleRule | null, refreshBrief, timezone, isPrivate, edit?: {widgetId, fields: list["title"|"subtitle"|"data"|"design"|"schedule"]}}` → `{id}`; deletes the agent's proposals older than 7 days first; a non-edit proposal with no room → 409 `limit_reached` "This agent has the most widgets it can have." (tool maps it to its `too_many` reply); `rule_problem` → 400 with its text.
  - `POST /v1/widgets/{id}/select` `{design: int 0–3, resolvedDesign: WidgetDesign, dashboardId}` → `{kind: "added"|"edited", widget: WidgetRecord}`. Node computes `resolvedDesign = chosenDesign(designs[i], data)` (form resolution stays TS display logic) where `data` is the proposal's data, or for an edit without `"data"` in its fields the target's data (read with `GET /v1/widgets/{editsWidgetId}`). Activate: `UPDATE … WHERE status='proposed' RETURNING` at Medium on the given dashboard (owner check), room check in the same transaction (400 "This agent has the most widgets it can have. Delete one first."), sets `data_updated_at`, `last_run_at`. Edit = port of `applyWidgetEdit` inside one transaction: claim the proposal (`proposed → applied`, `chosen_design`), lock the target `FOR UPDATE`, move only the listed fields (private flags only rise, `data_updated_at`/`sync_error` reset with data, `last_run_at` reset with schedule). Errors with today's texts: 404 "These designs are no longer available. Ask the agent to make new ones.", 409 "You've already picked a design for this widget.", 404 "This widget was deleted, so there's nothing to change.", 409 "You've already applied this change.", 400 "Create a dashboard first.", 404 "This agent no longer exists.". Node keeps composing the chat message (`describeRule`) and saving it through `saveAgentReply`.
  - `POST /v1/widgets/{id}/data` (`allow_run=True`, run principal only for its agent's widgets) `{data: WidgetData, isPrivate: bool, appendSeries: bool}` → 204; transaction with `SELECT … FOR UPDATE`; append keeps points whose labels are not in the new series, then the new ones, last 60; clears `sync_error`, sets `data_updated_at`. `mergeWidgetData` stays in the TS tools.
  - `PATCH /v1/widgets/{id}/schedule` `{rule?, timezone?, enabled?}` → `{widget: WidgetRecord, moved: bool, enabledChanged: bool}`; 404/400 texts as today ("This widget no longer exists.", "This widget has no update task to schedule.", "A widget's updates need to repeat.", `rule_problem`); resets `last_run_at` when moved or resumed.
  - `POST /v1/widgets/{id}/refresh` → 202 `{queued: bool}` (claim via `tasks.repository.claim_widget_update`, then `kick()`); 400 "This widget has no update task.".
  - `widgets/service.claim_overdue_widgets(engine, now) -> int`: active widgets with `refresh_brief`, a schedule, `schedule_enabled`, and `now > next_run_after(schedule, tz, id, last_run_at or created_at)` → `claim_widget_update` each. Registered as a `JobsService` due-work hook.
  - `GET /v1/widgets` no longer triggers anything; the Next route drops `catchUpWidgets`.
  - Widget tools call `getWidget`, `listWidgets`, `proposeWidget`, `writeWidgetData`; `runWidgetUpdate(auth, task, widget: WidgetForRun)` lives in `lib/widgets/run-update.ts`.

- [ ] **Step 1: Failing tests:** `test_proposal_prunes_old_and_checks_room`; `test_select_activates_once` (two concurrent selects → one 200, one 409); `test_select_edit_moves_only_listed_fields` (fields `["title"]` keeps data/design; `["data"]` raises private flag only upward); `test_edit_apply_once` (concurrent → one 409 "You've already applied this change."); `test_widget_payloads_round_trip_unchanged` (designs with legacy `layouts`, data without `goals` → GET identical, no nulls added); `test_data_append_keeps_last_60_and_is_serialised` (two concurrent appends → both sets of points present); `test_schedule_patch_rules` (once → 400; moved → `last_run_at` reset); `test_refresh_queues_once`; `test_widgets_get_is_a_pure_read`; `test_overdue_widget_is_claimed_once_by_the_worker` (fake now past due; second tick → no new task while one is active; paused → none); smoke entries.
- [ ] **Step 2–4:** Run → FAIL; implement; V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** in chat get widget designs, pick one (added at Medium, schedule card shown), pick again in another tab → 409 text; "Edit with AI" → Apply; change its update times / pause; "Update now" runs immediately through rca-jobs; set a widget's `last_run_at` back a day in psql → the worker refreshes it within 15 s; the dashboard poll never starts runs.

---

### Task 15: Schedules domain — proposals, confirm, edit, pause, delete, panel view

**Files:**
- Modify/Create: `src/rca/domains/schedules/{router,schemas,service,repository}.py`, `tests/integration/test_schedules_api.py`, `lib/api/schedules.ts`, `app/api/schedules/[scheduleId]/route.ts`, `app/api/schedules/[scheduleId]/confirm/route.ts`, `app/api/agents/[agentId]/schedules/route.ts` (pure read; catch-up stays in `lib/schedules/service.ts` and is called from this route until Task 16), `lib/agent-runtime/tools/schedules.ts`, `lib/agent-runtime/run.ts` (`listActiveSchedules`), `lib/schedules/rule.ts` (drop `jobsAvailable` from `SchedulingView`), `components/schedules/scheduling-panel.tsx` (drop the "jobs unavailable" note), `lib/schedules/message.ts` (new: `confirmMessage(view, nextRunAt)` + `describePermissions` moved from `service.ts`), `test_openapi.py`, `CLAUDE.md`
- Delete: `lib/schedules/store.ts`

**Interfaces:**
- Produces:
  - `schemas.py`: `SchedulePermissions{actions: [{action (^[A-Z0-9_]+$, ≤120), fixed: [{name ≤80, value ≤500}] ≤10}] ≤5, browser: str ≤300 | None}`; `ScheduleEdits` mirroring `scheduleEditsSchema` in `lib/schedules/input.ts` field-for-field; `ScheduleOut` (all columns the tools/panel need, camelCase) ; `SchedulingView` = today's TS type without `jobsAvailable` (`nextRunAt` from `rule.next_run_after`).
  - `service.narrow_permissions(offered, sent) -> SchedulePermissions | str` (port; texts "That action wasn't part of this schedule. Ask the agent to add it.", "Fill in where each action should go.").
  - Endpoints (`agents.use`): `POST /v1/agents/{id}/schedule-proposals` `{title, brief, rule, timezone, useBrowser, isPrivate, permissions?, widgetId, replacesScheduleId}` → `{id}` (prunes proposals > 7 days; room check `MAX_SCHEDULES_PER_AGENT = 20` unless replacing; widget must be the agent's active widget); `GET /v1/schedules/{id}` → `ScheduleOut`; `GET /v1/agents/{id}/schedules?status=active` → `list[ScheduleOut]`; `GET /v1/agents/{id}/scheduling?runs=20` (max 200) → `SchedulingView` (pure read); `POST /v1/schedules/{id}/confirm` `{answer: "decline"} | {answer: "confirm", schedule: ScheduleEdits}` → `{schedule: ScheduleOut, nextRunAt: str | None} | {declined: true}` — confirm = one transaction: claim `proposed → active` (`enabled`, `due_since = now()`, narrowed permissions, `browser` nulled without `useBrowser`), delete the replaced active schedule; errors "This schedule expired. Ask the agent to set it up again." (404), "You turned this schedule down." / "You've already confirmed this schedule." (409), `rule_problem`, "That widget no longer exists.", "This agent has the most scheduled tasks it can have. Delete one first." (400). Node composes the chat message (`confirmMessage`) and saves it. `PATCH /v1/schedules/{id}` `{enabled}` or `ScheduleEdits` → `ScheduleOut` ("This schedule has finished. Edit it to give it a new time." 409; "Its time passed while it was paused. Edit it to pick a new one." 409; edit reactivates a finished one; `due_since` reset when moved or resumed). `DELETE /v1/schedules/{id}` → 204 (confirmed ones only; runs stay).
  - `lib/api/schedules.ts`: one function per endpoint.

- [ ] **Step 1: Failing tests:** `test_confirm_once` (concurrent confirms → one 200, one 409); `test_confirm_narrows_permissions` (added action → 400 text; empty fixed → 400 text); `test_confirm_replaces_old_schedule`; `test_room_limit_20`; `test_edit_pause_resume_rules` (exact texts; `due_since` reset); `test_scheduling_view_matches_ts_shape` (keys of widgets/tasks/runs, `hasMoreRuns`); `test_scheduling_get_is_a_pure_read`; `test_malformed_and_foreign_ids_are_404`; smoke entries.
- [ ] **Step 2–4:** Run → FAIL; implement; V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** propose a schedule in chat, edit fields on the card, confirm (message with first run time), confirm again in another tab → 409; pause/resume/edit/delete in the panel.

---

### Task 16: Schedule runs through the worker; drop the CloudHike columns

**Files:**
- Modify: `src/rca/domains/schedules/{service,repository,router}.py`, `src/rca/domains/jobs/service.py` (register `claim_due_schedules`), `src/rca/db/app_tables.py`, `app/api/schedules/[scheduleId]/run/route.ts`, `app/api/agents/[agentId]/schedules/route.ts`, `lib/jobs/run-task.ts`, `db/schema.ts` (drop `jobRunId`, `jobScheduleIds`), `tests/integration/test_schedules_api.py`, `tests/integration/test_jobs_worker.py`, `tests/integration/test_schemas.py` (heads `{"0004","0007"}`), `test_openapi.py`, `CLAUDE.md`
- Create: `alembic/versions/0007_drop_cloudhike_columns.py`, `lib/schedules/run.ts` (`runScheduledTask`, `runPrompt`, `permissionsPrompt`, `describeActionTaken` moved from `service.ts`)
- Delete: `lib/schedules/service.ts`, `lib/schedules/sync.ts`, `lib/jobs.ts`

**Interfaces:**
- Produces: `POST /v1/schedules/{id}/run` → 202 `{queued: bool}` ("This schedule no longer exists." 404 for proposed/declined; works on paused ones) then `kick()`. `schedules/service.claim_due_schedules(engine, now) -> int`: active+enabled schedules with `next_run_after(rule, tz, id, due_since) <= now` → `claim_schedule_run`; a `once` rule is set `finished` as soon as it is due, whether or not a run was claimed (today's Jobs-fire semantics). `0007` (`down_revision="0006"`): drop `agent_tasks.job_run_id`, `widgets.job_schedule_ids`, `agent_schedules.job_schedule_ids` (downgrade re-adds them with their 0002 defaults); `app_tables` and `db/schema.ts` drop them.

- [ ] **Step 1: Failing tests:** `test_run_now_queues_once_and_dispatches`; `test_due_schedule_is_claimed_by_the_worker` (vector-like case: daily 08:07 Europe/Berlin, now just after → one task, `due_since` moved); `test_once_schedule_finishes_when_due_even_if_busy`; `test_paused_schedule_is_not_claimed`; `test_scheduled_run_result_reaches_chat_and_linked_widget` (finish success → message + widget task); `test_cloudhike_columns_are_gone`.
- [ ] **Step 2–4:** Run → FAIL; implement (the scheduling route drops the catch-up call); V-PY, V-INT, V-CONTRACT, V-TS → PASS; `git grep -n "areJobsAvailable\|jobScheduleIds\|jobRunId\|x-cloudhike"` → no hits in `app/ lib/ components/`.
- [ ] **Step 5: E2E:** `docker compose run --rm migrate` → `0007`; a schedule due in 2 minutes fires through rca-jobs and its report lands in chat; "Run now" works on a paused schedule; the panel's polling starts nothing.

---

### Task 17: Plant routes on the unified principal and camelCase; stream token from FastAPI

**Naming (owner decision):** every plant schema in `src/rca/api/schemas.py` and the stream messages (`ingest/hub.py` `StreamMessage` union) move onto `AppModel` (camelCase aliases); every plant query parameter becomes camelCase (`include_short` → `includeShort`, `show_ignored` → `showIgnored`, `show_info` → `showInfo`, `include_ignored` → `includeIgnored`, …) via `Query(alias=…)` — one shared helper in `api/windows.py`, no per-route copies. Regenerate `openapi.json` + types, then update every consumer under `lib/rca/*`, `components/plant/*`, `hooks/*` and `app/dashboard/(workspace)/plant/**` (the type checker lists them; no hand-kept field maps). Extra failing tests: `test_plant_json_is_camel_case` (walks every plant response model in the OpenAPI document: no `_` in any property name), `test_plant_query_params_are_camel_case` (same for parameters), `test_stream_messages_are_camel_case`; on the TS side the existing `lib/rca/*.test.ts` updated to the new field names. E2E as in Step 5 below covers the renamed fields on every plant page.

**Files:**
- Modify: `src/rca/api/deps.py` (remove the legacy `aud="rca-api"` bearer path), `src/rca/core/auth.py` (the `member`→`operator` legacy mapping goes; `dev-token` stays for the WS), `src/rca/api/windows.py`, `src/rca/api/routers/{alarms,assets,incidents,tags,series}.py` (raise `DomainError`s), `src/rca/domains/auth/router.py` (+ stream-token), tests under `tests/unit/test_api*.py` + `tests/conftest.py` (session principals instead of JWT bearers), `lib/rca/client.ts`, `app/api/rca/[...path]/route.ts`, `app/api/rca/stream-token/route.ts`, every caller of `lib/rca/client.ts` (pass `ApiAuth`), `.env.example`, `services/rca-service/.env.example`, `test_openapi.py`, `CLAUDE.md`, READMEs
- Delete: `lib/rca/token.ts`, `lib/rca/token.test.ts`
- Also (Phase 2 final-review carry-overs, ruled in for this task): `core/auth.py` (stream tokens carry their own audience/`use` claim, and the dismiss route and every other bearer route refuse them), `src/rca/api/routers/meta.py` + `schemas.Meta` (server wall time `serverNow`, so "Detection paused" in `components/plant/detection-notice.tsx` no longer judges `detect_last_seen` by the browser clock), `components/plant/*` + `hooks/use-rca-stream.ts` (one shared stream provider per page: the overview opens two WebSockets today, the stacker grid and the priority banner)

**Interfaces:**
- Produces: `POST /v1/auth/stream-token` (`require(Permission.PLANT_READ)`) → `{token, expiresIn: 60}` (`sign_token` of the principal). Plant error codes: `invalid_window` (3 window errors), `out_of_scope` (alarms 422, assets 404), `incident_not_found` (404), `incident_already_dismissed` (409), `invalid_asset` (422), `invalid_tags` (422); `detail` texts unchanged. `lib/rca/client.ts`: `rcaFetch<T>(path, auth: ApiAuth, init?)` and the typed getters take `auth` instead of `user`, built on `api()`/the same base URL and a 5 s timeout. The BFF forwards with the session bearer; the stream-token route returns `{ token, url: RCA_WS_PUBLIC_URL }` with the token from FastAPI. Next no longer reads `RCA_SHARED_SECRET`.

- [ ] **Step 1: Failing tests:** `test_plant_routes_refuse_a_jwt_bearer` (legacy token → 401); `test_plant_errors_have_codes` (each raise → its code, detail unchanged); `test_stream_token_works_on_the_websocket` (token from the endpoint opens `/v1/stream?token=`); `test_operator_can_dismiss` and `test_dismiss_stores_name_and_sub` (from the session principal); `test_a_stream_token_is_refused_as_a_bearer` (a token from `/auth/stream-token` on `POST /incidents/{id}/dismiss` → 401); `test_meta_carries_the_server_wall_time` (+ the TS pure part: the paused judgment uses it, not `Date.now()`); a render test or page check that the overview opens one WebSocket; route-permission test still green.
- [ ] **Step 2–4:** Run → FAIL; implement; V-PY, V-CONTRACT, V-TS → PASS; `git grep -n RCA_SHARED_SECRET -- app lib components hooks .env.example` → none.
- [ ] **Step 5: E2E:** plant overview, stacker page, trends (live), incidents (dismiss once, again → 409 text), alarm journal "Load older"; the live stream reconnects with fresh tokens.

---

### Task 18: `web` image and Compose service

**Files:**
- Create: `Dockerfile.web`, `.dockerignore`, `infra/env/web.env.example`
- Modify: `next.config.ts` (`output: "standalone"`), `docker-compose.yml` (service `web`; `rca-jobs` `JOBS_TARGET_URL=http://web:3000`), `services/rca-service/.env.example` (`RCA_ALLOWED_ORIGINS` keeps `http://127.0.0.1:3000,http://localhost:3000`), `README.md`, `PROJECT_SETUP.md`, `CLAUDE.md`

**Interfaces:**
- Produces: `Dockerfile.web` multi-stage (`node:22-bookworm-slim` ≥ 22.18; `npm ci`; `npm run build` with build args `NEXT_PUBLIC_APP_URL`; runtime copies `.next/standalone`, `.next/static`, `public`; non-root user; `node server.js` on port 3000; Stagehand stays an external package — verify it is present in the standalone `node_modules`). Compose `web`: build from repo root, `ports: ["127.0.0.1:3000:3000"]`, `env_file: [infra/env/web.env, infra/env/jobs.env]` (`web.env`: `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `AGENT_SECRETS_KEY`, `BROWSERBASE_API_KEY`, `COMPOSIO_API_KEY`), `environment: RCA_API_URL=http://rca-api:8080, RCA_WS_PUBLIC_URL=ws://127.0.0.1:8080/v1/stream, JOBS_TIMEOUT_SECONDS`, depends on `rca-api` healthy, healthcheck `GET http://127.0.0.1:3000/` 200. `npm run dev` on the host keeps working (`RCA_API_URL=http://127.0.0.1:8080`, worker pointed at `host.docker.internal:3000`).

- [ ] **Step 1:** Read `node_modules/next/dist/docs/01-app/02-guides/self-hosting.md` and `03-api-reference/05-config/01-next-config-js/output.md`.
- [ ] **Step 2:** Implement; `docker compose build web` → succeeds; V-TS → PASS.
- [ ] **Step 3: E2E:** `docker compose up -d web rca-jobs` (host `npm run dev` stopped) → http://127.0.0.1:3000 signs in, chat streams, a background task dispatched to `http://web:3000` completes; `docker compose exec web env` shows no database URL or `RCA_SHARED_SECRET`.

---

### Task 19: Remove Drizzle, setup wizard, CloudHike and old env; tripwire; docs

**Files:**
- Create: `lib/no-db-access.test.ts`, `components/setup/not-configured.tsx`
- Modify: `package.json` (remove `drizzle-orm`, `postgres`; `npm install` updates the lock), `app/page.tsx` + `app/(auth)/layout.tsx` (not configured → `<NotConfigured />`: "Set RCA_API_URL to the API address and restart."), `lib/setup/status.ts` (only `isAppConfigured`), `.env.example` (drop `DATABASE_URL`, `DIRECT_URL`, `JOBS_API_URL`, `JOBS_API_KEY`, `JOBS_TARGET_URL`, `CLOUDHIKE_*`, `RCA_SHARED_SECRET`; add `JOBS_SIGNING_SECRET`), `README.md`, `PROJECT_SETUP.md`, `services/rca-service/README.md`, `CLAUDE.md` (stack, file map, env, scripts, Progress Log), `docs/rca/PLAN.md` roles line
- Delete: `db/`, `app/setup/`, `components/setup/setup-screen.tsx`, `components/setup/setup-wizard.tsx`, `lib/setup/cloudhike-api.ts`, `lib/setup/env-file.ts`, `app/api/setup/`, any remaining `lib/**` file importing `@/db`

**Interfaces:**
- Produces: `lib/no-db-access.test.ts` (pattern of `lib/landing/page-source.test.ts`): walks `app/`, `lib/`, `components/`, `hooks/`, `proxy.ts`, `next.config.ts`, `scripts/` for `.ts/.tsx/.mjs/.js` and asserts none matches `/from ["'](drizzle-orm|postgres)["']|from ["']@\/db["']|DATABASE_URL|DIRECT_URL/`; asserts `package.json` dependencies have neither `drizzle-orm` nor `postgres`; asserts no `db/` directory.

- [ ] **Step 1: Write** `lib/no-db-access.test.ts`. **Step 2: Run** `npm test` → FAIL (db/ still exists).
- [ ] **Step 3: Delete and edit** as listed; `git grep -n "drizzle\|@/db\|DATABASE_URL\|CloudHike\|JOBS_API" -- . ':!docs/rca' ':!docs/superpowers'` → only historical docs.
- [ ] **Step 4: Run** V-PY, V-INT, V-CONTRACT, V-TS → PASS.
- [ ] **Step 5: E2E:** remove `DATABASE_URL` from `.env.local`; `npm run dev` + compose → every page works.

---

### Task 20: Acceptance on an empty volume

**Files:**
- Create: `docs/superpowers/reports/2026-12-08-fastapi-data-access-acceptance.md`
- Modify: `CLAUDE.md` (Progress Log)

- [ ] **Step 1: Fresh stack in a separate project** (never touch `blyzk-db`): `docker compose -p blyzk-accept up -d --build` (its volume is `blyzk-accept_blyzk-db`), with the same env files.
- [ ] **Step 2:** `docker compose -p blyzk-accept ps` → `migrate` exited 0; `db`, `mosquitto`, `rca-api`, `rca-jobs`, `web`, `ingest-mqtt`, `rca-detect` healthy/running; `docker compose -p blyzk-accept exec db psql -U postgres -d blyzk -c "select version_num from public.alembic_version"` → `0004`, `0007`.
- [ ] **Step 3:** `docker compose -p blyzk-accept exec rca-api python -m rca.cli create-admin --email admin@blyzk.test --name Admin` → password printed; the sign-in page showed the command before this.
- [ ] **Step 4:** At http://127.0.0.1:3000: sign in → forced password change → create dashboard → create agent → chat (streaming, approval card if Composio set) → widget designs → pick → "Update now" → result on the widget via rca-jobs → propose + confirm a schedule due in 2 minutes → it fires via rca-jobs and its report lands in chat → background task in chat → result in chat → Usage page shows the runs → Users: add an operator, sign in as operator (no Users tab, plant pages visible) → plant overview, incidents, trends, alarm journal (with `--profile replay`).
- [ ] **Step 5:** `docker compose -p blyzk-accept logs rca-api rca-jobs web migrate | Select-String -Pattern "Traceback|ERROR|error:|permission denied|does not exist"` → nothing relevant (record any hit and its cause).
- [ ] **Step 6:** V-PY, V-INT, V-CONTRACT, V-TS on the final tree → PASS. Write the acceptance report (steps, results, counts of tests, open issues). `docker compose -p blyzk-accept down -v` removes only the acceptance project.
