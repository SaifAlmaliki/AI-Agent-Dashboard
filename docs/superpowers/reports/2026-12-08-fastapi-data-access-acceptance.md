# Acceptance: FastAPI as the only database client (Task 20)

Date: 2026-12-09. Run on an **empty volume** in a separate Compose project `blyzk-accept` (volume `blyzk-accept_blyzk-db`),
built from the final tree with the same git-ignored `infra/env/*.env`. The dev project's volume
(`ai-agentic-dashboard_blyzk-db`) was never touched: it was only `stop`ped and `start`ed again.

Result: **PASS** for all six steps. One bug found and fixed in a line (the landing page, below); no open blockers.

## Steps and results

| # | Step | Result |
|---|------|--------|
| 1 | `docker compose -p blyzk-accept config`: the only volume resolves to `blyzk-accept_blyzk-db`, no fixed `name:`, no `container_name:`. Dev project stopped (`docker compose stop`), no host `npm run dev`. `docker compose -p blyzk-accept up -d --build`; then `--profile replay up -d replay` | OK. The first `up` printed all containers started yet exited 1 under PowerShell (progress on stderr); nothing was wrong |
| 2 | `migrate` exited 0; `db`, `mosquitto`, `rca-api` (healthy), `web` (healthy), `rca-jobs`, `ingest-mqtt`, `rca-detect` running. `select version_num from public.alembic_version` | `0007` and `0004` |
| 3 | The sign-in page showed `docker compose exec rca-api python -m rca.cli create-admin --email … --name …` (no admin yet). Ran it for `admin@blyzk.test`: password printed. After that the hint was gone | OK |
| 4 | Real Chrome (Playwright, headless) at `http://localhost:3000`, see below | OK, with the notes below |
| 5 | Logs of `rca-api rca-jobs web migrate` grepped for `Traceback|ERROR|error:|permission denied|does not exist` | **No hit** (details below) |
| 6 | V-PY, V-INT, V-CONTRACT, V-TS on the final tree | PASS (counts below) |

### Step 4 in the browser

- **Sign in** as the CLI admin went straight to the app (`/dashboard/create`): the admin made by `create-admin` is *not*
  forced to change the password (by design: `users.service.create_admin` sets `must_change_password=False`). The forced
  change was checked with the operator (below).
- **Create dashboard** (name, Blank template) OK. **Create agent** ("Acceptance Agent", with instructions) OK.
- **Chat**: reply shown. Wire check with `POST /api/agents/{id}/chat`: headers arrive when the first event does
  (~10 s on this loaded machine), then 49-52 NDJSON chunks over ~0.8-0.9 s, with and without `Accept-Encoding: gzip`; the
  page grew in several steps, so it is not a single flush. **Approval card: skipped.** `COMPOSIO_API_KEY` is set and the
  Apps page lists 26 apps ("0 of 26 connected"), but no app can be connected without a real OAuth login to a third-party
  account, so no tool asks for an approval.
- **Widget designs** (UTC clock): two design cards, picked "Clean clock" → widget on the dashboard, the agent offered the
  update schedule (15 min). **Update now** (card menu): the widget showed "Updating", then the new time 9 s later. That
  run was started at once by rca-api's `kick()` (`dispatched_at` 20 ms after `created_at`, the line `POST
  http://web:3000/api/jobs/agent-tasks 202` is in rca-api's log); rca-jobs is the fallback and the scheduler.
- **Widget schedule**: the first scheduled update (+15 min) was queued and dispatched by **rca-jobs** (task source
  `widget`, its log shows the run-route call).
- **Schedule due soon**: asked for a one-time run at 21:33 Europe/Berlin; confirm card → "Scheduled: …" at 21:29:32. At
  21:33:11 (20:33:11 UTC) rca-jobs created the task (source `schedule`, 1 dispatch attempt, finished 2 s later) and the
  report ("The status is ACCEPTED: …") landed in the chat as "Scheduled task … finished".
- **Background task** ("MQTT facts"): started from chat, "Working in the background", result posted in the chat
  ("Background task … finished: 1. … 2. … 3. …"). Dispatched at once by rca-api's `kick()`.
- **Usage page**: 7 agent runs, 314k tokens; by activity Chats 4 / Widget updates 2 / Background tasks 1; later runs added.
- **Users**: added "Olivia Operator" (role operator, generated temporary password). Her sign-in landed on the forced
  "Choose a new password" page; `/dashboard` redirected back to it until the password was changed. After that she has no
  Users tab, `/dashboard/settings/users` shows no users UI, and her Settings has only Usage and Account. She has no
  dashboard yet (as before), so she created one. **Plant pages visible**: overview (priority-stop banner), incidents,
  alarm journal, trends all rendered.
- **Plant with `--profile replay`** (speed 10 default): as admin, overview (32 stackers mapped, live updates on), incident
  list (4 at 09:40 replay time; 8 incidents, 49 stops, 90 anomalies, 54.6k alarm events when stopped), an incident detail
  with timeline and filters, trends (3 tags, chart drawn), alarm journal (221 rows), stacker 07. Five `/v1/stream`
  sockets were opened during the walk (one per page load, as before). The replay got to **11:28 replay time** (about 600k
  of the events, not the whole day) before I stopped it; the brief asked for ~06:00.

The browser console showed only `404 favicon.ico` (the app has no favicon; same as before this work).

### Step 5: log hits

None in `rca-api rca-jobs web migrate`. A wider search of all services found only:

| Where | Hit | Cause |
|-------|-----|-------|
| db | `initdb: warning: enabling "trust" authentication` and `background worker … trying to connect to template database` | stock image first start (init scripts) |
| db | `WARNING: failed to launch job 1 "Telemetry Reporter" / job 3 "Job History Log Retention Policy": permission denied to run background job as superuser "postgres"` | TimescaleDB's own jobs, owner is postgres; harmless |
| db | `canceling statement due to user request` x3, `autovacuum worker took too long to start` x2 | a checkpoint took 129 s while the image was building (Docker Desktop disk contention); the statements are `ingest-mqtt` / `rca-detect` writes that hit their client timeout |
| ingest-mqtt, rca-detect | `write_retry` `TimeoutError()` (8 lines, 19:59-20:08 UTC) | the same slow period; the writers retried and succeeded, no data was lost |
| db | `column "kind" / "started_at" / "name" does not exist` | my own wrong column names in `psql` |

## Step 6: verification on the final tree

| Set | Command | Result |
|-----|---------|--------|
| V-PY | `uv run ruff check src tests`; `uv run pytest -q` | ruff clean; **1415 passed, 4 skipped**, 450 deselected |
| V-INT | `RCA_TEST_DATABASE_URL=…5433…`, bus `127.0.0.1:1884`, `pytest -m integration -q` | **453 passed, 1 skipped**, 1415 deselected (9 min 27 s on this machine) |
| V-CONTRACT | `export_openapi`, `npm run rca:types` | `git diff` shows no contract change; `test_openapi.py` 16 passed |
| V-TS | `npm test`; `npx tsc --noEmit`; `npm run build` | **315 passed**, 0 failed; tsc exit 0; build succeeded (`/` is now dynamic) |

The skips are tests that need a source broker or the OPC UA simulator (`RCA_TEST_OPCUA_ENDPOINT`, container `twin-opcua-sim`
is not running); unchanged by this work.

## Found and fixed during acceptance

- **The landing page said "This copy of blyzk isn't set up yet" in the `web` container.** `app/page.tsx` had no dynamic
  API call on the "not configured" path, so `docker build` (no `RCA_API_URL` in the image) prerendered that page as
  static HTML (`x-nextjs-prerender`, `s-maxage=31536000`) and Docker users always saw it at `/`. Fix: `export const
  dynamic = "force-dynamic"` in `app/page.tsx` (as `app/(auth)/layout.tsx` and `change-password` already do). After a
  rebuild only `_not-found` and `_global-error` are static. This is the one change to source in this task.

## Open issues and notes

1. **PROJECT_SETUP gaps**, fixed in two sentences (§3.2, §3.4): `openssl` is not on a stock Windows machine (a Python
   one-liner is now next to it); "People are forced to change their password on first sign-in" did not say that the CLI
   admin is not. Still not written down: the first start builds two images and takes several minutes; `replay` needs the
   `replay` profile (the guide only points to `dev-replay.ps1`/`make replay`); the app shows `localhost` while the stream
   URL says `127.0.0.1` (works); the optional-key features can only be checked by connecting a real account.
2. The owner's repo-root `.env` (git-ignored) still held old CloudHike/Drizzle keys (`JOBS_API_*`, `ADMIN_*`,
   `RCA_SHARED_SECRET`, …) when I started; none is read any more. Cleaning it is the owner's call.
3. Image tags are fixed (`blyzk/rca-service:dev`, `blyzk/web:dev`), so building in another project retags them: the dev
   containers keep running the old image id, but `docker compose up` for the dev project afterwards uses the new one.
4. A background task and "Update now" are started at once by rca-api's `kick()`; rca-jobs starts scheduled work, due
   widgets, and anything `kick()` missed. Both paths were seen.
5. Replay alarm text from the CSV shows a broken character (`Schutzt�r`): source data encoding, not new.
6. Not covered: approval card (no connected app), cloud browser (`BROWSERBASE_API_KEY` set but not driven), two-tab and
   rca-api-down E2E (covered by unit tests and Task 4).

## Teardown

No `down -v`. `docker compose -p blyzk-accept --profile replay stop` ran; the acceptance containers and volumes remain for the
controller to remove after checking:

- containers: `blyzk-accept-db-1`, `-mosquitto-1`, `-migrate-1`, `-rca-api-1`, `-rca-jobs-1`, `-rca-detect-1`,
  `-ingest-mqtt-1`, `-web-1`, `-replay-1`
- volume `blyzk-accept_blyzk-db`, and two anonymous volumes of `blyzk-accept-mosquitto-1`
  (`e9d2c5b20da4…`, `c9c166980d55…`); network `blyzk-accept_default`
- the dev project was brought back with `docker compose start`: all services healthy/running, `migrate` exited 0; its
  volume `ai-agentic-dashboard_blyzk-db` is still there
