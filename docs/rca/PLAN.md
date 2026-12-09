# Knowledge Twin RCA — pilot plan

Date: 2026-12-07 · Status: approved 2026-12-07 · Phase 0 deliverable

Phase 1 complete (2026-12-07, commits `76b323b..173b7a5` plus the docs commit; report: [phase-1-report.md](phase-1-report.md)).
Phase 2 complete (2026-12-08, commits `44add8a..e3da287` plus the docs commit of the final acceptance; report: [phase-2-report.md](phase-2-report.md)): stop log, incidents, anomalies, `rca-detect`, priority-stop banner, incident list and timeline, alarm journal, anomaly bands on trends. Acceptance on the 19 Nov replay: 52 stops, 33 of them 30 s or longer, 10 incidents, 96 anomalies; live, restart and recompute give identical rows. Final tests: 832 unit and 79 integration Python tests, 204 Node tests. Open decisions and pending browser checks are in the report.
Task 11b (one database, Alembic only, per-container secrets) was added to Phase 1 and is done. The follow-up plan "Data
access moves to FastAPI" (section 4, "Data ownership") follows Phase 2 (re-sequenced 2026-12-07: Phase 2 touches no
Next.js tables) and must land before Phase 5. Order: Phase 2 → data access → Phases 3–5. The plan is written
([2026-12-08-fastapi-data-access.md](../superpowers/plans/2026-12-08-fastapi-data-access.md), 20 tasks; design
[2026-12-08-fastapi-data-access-design.md](../superpowers/specs/2026-12-08-fastapi-data-access-design.md)). It also settles one
naming style for the whole API (camelCase fields and query parameters, kebab-case path segments, snake_case only in SQL),
the roles operator, engineer and admin, and one database credential for every backend program. Phase 2 design:
[phase-2-design.md](phase-2-design.md).

## 1. Intent

PowerCo's stacking area (OP100, 32 stackers) loses production to downtime. Most of a stop is spent working out *why* it
stopped. blyzk becomes the knowledge twin on a pilot laptop: it reads the line read-only through Cybus Connectware,
detects stops and anomalies, correlates them with engineering knowledge, and proposes a root cause with evidence. An
operator or engineer approves what happens next. Nothing is ever written to a PLC.

**Success:** a 50% cut in downtime on the pilot stacker, reached by finding the root cause faster. No formal baseline
period is planned (decided 2026-12-07). The stop log still records when each stop started, when the RCA was ready, when a
cause was confirmed and when the stacker ran again, so the effect can be shown later if PowerCo asks for numbers.

**Network:** PowerCo opens the firewall so the laptop reaches Cybus on the plant network and OpenRouter / Composio on the
internet at the same time. If OpenRouter is unreachable, the RCA still returns the ranked causes and evidence, marked
"report text unavailable".

**Users:** operators and engineers use the laptop's own browser. The Compose stack binds to localhost only; serving other
devices on the plant LAN (TLS reverse proxy) is a later option, not built now.

**Pilot scope:** stacker 7 (`de.sz.cp:1.stacking:7.*`). The overview shows all 32 stackers; only stacker 7 is clickable
and analysed. Everything is configured per stacker type, so widening the scope is a config change. Stacker 7 replaced the
first pick, stacker 13, on 2026-12-07 after a stop-by-stop comparison of all stackers (section 3).

## 2. Goals, non-goals, anti-goals

Goals
- Read-only ingest of the MAA stream from Cybus over MQTT; CSV replay of 19 Nov 2026 for development and demos.
- An OPC UA adapter that is built, tested against a simulator, and off by default.
- Stacking-area overview, live trends, incidents with timeline, RCA (causal ranking + 8D/Ishikawa report), documents
  with cited retrieval, human approval of recommended actions, audit trail.
- A stop log per stacker (start, RCA ready, cause confirmed, running again).
- Everything runs on the pilot laptop with Docker Compose.

Non-goals (this pilot)
- Any write to a PLC, Cybus, MES or ERP. There is no write code path at all, not even behind a flag.
- Connecting to the Beckhoff IPC or the TF3500 fast logger (adapter interfaces only).
- Databricks export, 3D control panel, DE/AR translations, management reports page (later phase).
- Video evidence (Phase 6 is an interface stub only).

Anti-goals (a failure even if it works)
- Replayed data that can be mistaken for live data.
- A root cause shown without evidence, or a confident answer when the evidence is thin.
- An action that runs without an explicit approval click and a confirmation dialog.
- Raw plant streams leaving the laptop. Only alarm texts, tag summaries and document excerpts go to the LLM.

## 3. Repo findings (Phase 0 audit)

| Area | Finding | Consequence |
|---|---|---|
| Framework | Next.js 16.2, App Router, RSC, React 19.2, TS strict. `proxy.ts` replaces middleware | New pages under `app/dashboard/(workspace)/plant/`; check `node_modules/next/dist/docs/` before new APIs |
| UI | shadcn `base-nova` on `@base-ui/react` (not Radix), Tailwind 4 CSS-first, lucide, recharts 3 | No new UI kit. Trends on recharts. Add `@xyflow/react` for the causal graph only |
| Theme | Blue theme tokens in `app/globals.css`, dark tokens exist, no ThemeProvider | Status colours as new tokens next to the existing ones |
| Shell | `AppSidebar` + `DashboardHeader` in `app/dashboard/(workspace)/layout.tsx` | Add a "Plant" sidebar group; same header |
| Auth | In-app sessions (`lib/session.ts`), roles `admin` / `member`, `requireUser`, `requireAdmin` | Roles become `admin` / `engineer` / `operator`; add `requireRole` |
| DB | Drizzle 0.45 + postgres-js, CloudHike Postgres, `schemaFilter: public` | One system, one database (decided 2026-12-07, see "Data ownership" in section 4) |
| State | No client state library; server components + small fetch/poll hooks | Same pattern: `useRcaStream` hook for the WebSocket, no new store |
| LLM | OpenRouter (OpenAI-compatible), `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | rca-api uses the same key and base URL through the `openai` Python SDK, configurable |
| Tests | `node --test` over `lib/**/*.test.ts` | Keep; pure TS helpers under `lib/rca/` get tests there |
| Tooling | No `make` on the dev machine; Python 3.13, Docker 29, Compose v5, Node 24 | `Makefile` plus `scripts/demo-rca.ps1`; both call `python -m rca.demo` |
| Data | `nov 19 all signals/_Clone__MAA_Query.csv` (5.4 GB, 2.04 M rows, not time-sorted), now git-ignored | Replay needs a one-time prepare step (filter + sort) |

### What the data says (scans of the CSV, 2026-12-07)
- Type 46 bodies: `data: { "<tag_key>": [ {value, name?, orig_ts}, … ] }`, several tags per message, mostly `deprecated_…`
  keys (e.g. `deprecated_e_stacking_separator_tension`, `deprecated_anode_unwinding_tension`, cut counts, pipe air speeds).
  Setpoint and limits are 0 on this stream. `orig_ts` can differ from `gateway_ts` by tens of seconds.
- `machine_packml_state` / `machine_packml_mode` are published on change by the stackers and other cp machines.
- Type 33 alarms: `alert_number, alert_type (alarm|info|warning), alert_text, alert_state (active|reset), alert_timestamp`.
- Stations are encoded in tag keys and alarm texts: A (anode feed), cathode feed, C, D, E stacking, G robot (`GVL_E…`, `E stacking_…`).
- Stackers 6, 11, 14–20, 26, 27 are silent in this window; 21–28 publish only `machine` and `continuous-data`.

**Why stacker 7.** Stops = PackML leaving Execute for ≥ 30 s. "Signal precursor" = a non-counter tag whose mean in the
2 or 5 min before the stop is ≥ 3σ from the 30 min before that. "Lift" = how much more often an `alarm`-class alarm
appears in the 2 min before a stop than in a random 2-min window.

| Stacker | Process tags | Stops ≥ 30 s | Stop minutes | Real alarm before stop | Signal precursor | Recurring stop alarms |
|---|---|---|---|---|---|---|
| **7** | 26 | **32** | 255 | 23 | **9** (separator tension C 5, E 3, D 1) | E separator unwinding correction motor limit (51176, lift 4.3, 3 stops), E motor wrong position (52186, 2), suction-cup vacuum C/D |
| 4 | 24 | 22 | 137 | 21 | 4 | Mostly camera-not-on alarms (integration noise) and tape surplus |
| 3 | 25 | 15 | 43 | 15 | 4 | Tape surplus |
| 13 | 16 | 9 | 28 | 9 | 3 (D separator tension) | Each stop has a different one-off motor fault; its belt-deviation alarms fire constantly and don't separate stops from running |

Stacker 7 has the most stops to learn from, the richest signals (traction pressures and remaining material too — the
Material branch of 6M), separator tension precursors on 9 stops, and failure modes that repeat. Caveats: four stops last
31–82 min and are probably planned or integration holds; camera-not-on alarms look like commissioning configuration.
Both are on the engineer's review list.

## 4. Architecture

```
 Cybus Connectware ──MQTT (MAA envelope, TLS)──► ingest-mqtt ─┐
 CSV replay (dev) ──► Mosquitto (dev) ──────────► ingest-mqtt ─┤   normalized TagPoint / AlarmEvent / ModeEvent
 Cybus/Beckhoff OPC UA (later) ─────────────────► collector-opcua (off) ─┤
                                                               ▼
                                   Timescale (hypertables) + internal MQTT bus  twin/v1/<asset_path>/<kind>
                                                               │
                                                           rca-api (FastAPI)
                         detect · incidents · stop log · RAG · RCA agent · approvals · audit · REST + WS
                                                               │  REST (server-to-server, signed JWT)
                                           Next.js (blyzk) ────┤  WS (browser, short-lived signed JWT)
                                                               ▼
                                              OpenRouter (LLM)  ·  Composio (unchanged)
```

All containers run on the laptop. Only OpenRouter and Composio are reached over HTTPS.

### Data ownership (decided 2026-12-07)
blyzk is one system: frontend (Next.js), backend (FastAPI), database (one Postgres database `blyzk`).
- **One database, one migration tool.** Alembic (in `services/rca-service/alembic`) owns every table: app tables in schema
  `public` (converted once from `db/schema.ts`), plant tables in schema `twin`. drizzle-kit is removed. Done in Phase 1 (Task 11b).
- **Only the backend touches the database (done 2026-12, plan "Data access moves to FastAPI",
  `docs/superpowers/plans/2026-12-08-fastapi-data-access.md`).** FastAPI is the single gateway to all data; Next.js is
  frontend + a thin API proxy with no database credentials, no Drizzle and no `postgres` driver (a test,
  `lib/no-db-access.test.ts`, fails if either comes back).
- **Roles:** `blyzk_owner` runs migrations; `blyzk_api` is the one technical login of every backend program (`rca-api`,
  `rca-jobs`, `ingest-mqtt`, `rca-detect`, the collector, replay): DML on `twin` and `public`, no DDL, no access to
  `alembic_version`. `twin_app` and `blyzk_app` are gone. Each container receives only its own secret.

### Approaches considered for the Python side
- **A. One codebase, several processes (chosen 2026-12-07).** One `uv` project in `services/rca-service` with shared
  Pydantic models and three entrypoints run as separate containers: `ingest-mqtt`, `collector-opcua`, `rca-api`.
  Connectors publish normalized data to the internal bus and write to Timescale. Parts scale independently; models can't drift.
- B. Fully separate services per connector. Cleanest isolation, but duplicated models and more upkeep for a one-laptop pilot.
- C. One FastAPI process with connectors as background tasks. Simplest to run, but a stuck connector slows the API and it
  scales poorly past a few stackers.

### Direct protocol clients, not MCP (approved 2026-12-07)
Ingest uses a native MQTT client (`aiomqtt`) and a native OPC UA client (`asyncua`), not MCP clients of the IndustriAgents
servers: MCP servers are stdio tools for an agent's on-demand calls, and the stream here is ~5,500 msg/min. The RCA agent
may use MCP later for on-demand reads. The IndustriAgents mock plant is still used to test the OPC UA client.

## 5. Data model (rca-service, Pydantic v2 — source of truth for the TS types)

- `TagPoint {asset_path, tag, value: float|str|bool, unit?, quality: good|uncertain|bad, timestamp, source_ts?, gateway_ts,
  source: mqtt|opcua|replay, raw_key}`. `asset_path` is UNS-style: `de.sz/cp/stacking/7/E`. `timestamp` is `orig_ts`
  when within 5 min of `gateway_ts`, else `gateway_ts` with `quality=uncertain` and a `clock_skew` flag.
- `AlarmEvent {asset_path, alert_number, alert_type, text, state: active|reset, timestamp, event_id}` — active/reset paired
  on `(equipment, alert_number)` into `AlarmInterval`.
- `ModeEvent {asset_path, mode: automatic|manual|step, state: activated|deactivated, timestamp}`.
- `StackerState {stacker, state: running|stopped|suspended|unconfirmed, since, active_alarms, top_alarm, freshness_s}`.
- `Stop {id, stacker, station?, started_at, detected_at, rca_ready_at?, cause_confirmed_at?, cause_confirmed_by?, resolved_at?, dismissed}`.
  `resolved_at` = counters advancing again in automatic.
- `Incident`, `Anomaly`, `RcaReport` (8D + Ishikawa 6M), `RootCauseCandidate {node, score, confidence, evidence[], citations[]}`,
  `Citation {doc_id, title, page, section, excerpt}`, `Action`, `AuditEntry`.

**Stacker type template** (`config/stacker.yaml`): tag alias map (`deprecated_x` → `x`), station regexes (A/C/D/E),
units, detector settings per tag, alarm classes, causal-graph skeleton (station → unwinding tension → separator tension →
correction motor → alarm → stop, suction-cup vacuum → pick failure → stop, etc.). Each stacker is an instance of the template. Unknown tags are kept and listed, not dropped.

**Scopes:** `TWIN_OVERVIEW_SCOPE=stacking:*` ingests alarms + mode for all stackers (overview). `TWIN_RCA_SCOPE=stacking:7`
ingests full process values and runs detection/RCA. Widening RCA is a config change.

**State rules (overview tiles):** alarms alone never mean "stopped" (stacker 7 raises ~480 alarm and info activations
an hour, most while running). The primary signal is **PackML** (ISA-TR88 numbering), published on change in type 46 as `machine_packml_state`
and `machine_packml_mode` (seen on stackers 7, 13 and other cp machines on 19 Nov; stacker 13 showed states 2, 4, 6, 11, 15 and modes 1, 3):
- running = state 6 Execute
- stopped = 2 Stopped, 8 Aborting, 9 Aborted, 10 Holding, 11 Held, 7 Stopping
- suspended = 4 Idle, 5 Suspended, 13 Suspending, 3 Starting, 1 Clearing, 15 Resetting, 12/14 Un-holding/-suspending, or mode 3 Manual / 2 Maintenance
- unconfirmed = no message from the stacker within the freshness window (default 5 min), or no PackML value seen yet
The last PackML value persists until the next change. Fallback when a stacker has no PackML: cut counters stall > 60 s
(stopped), type-34 mode not automatic (suspended). A stop runs from leaving Execute until Execute again; stops shorter
than a template minimum (default 30 s) are logged but don't open incidents. Alarms active around a stop become its context
and candidate trigger. The PackML mapping lives in the template and is on the PowerCo engineer's review list. Operators
confirm or dismiss each detected stop.

**Field sources on MQTT:** Cybus carries the same `{meta, data}` envelope as the CSV `value` column. Equipment comes from
`meta.source_id`, event time from `meta.gateway_ts` and per-point `orig_ts`, contract from `meta.payload_type_id`. The MQTT
topic is only used for subscription, never parsed for identity. Bronze columns outside `value` are used by replay only.

**Normal window for causal fitting:** stretches where the stacker runs in automatic with counters advancing and no stop
within ±10 min. If less than a configured minimum (default 30 min) exists, the RCA report says the baseline is thin and caps confidence.

## 6. rca-service layout

```
services/rca-service/
  pyproject.toml  uv.lock  Dockerfile  Makefile  README.md  .env.example
  config/stacker.yaml
  alembic/                                   migrations for the twin database
  src/rca/
    core/        settings (pydantic-settings), logging (structlog JSON), models (Pydantic), auth (JWT verify), db (SQLAlchemy 2 async + asyncpg)
    connectors/  base.py (Connector protocol), maa.py (MAA envelope parser → models), mqtt.py (aiomqtt, TLS, reconnect),
                 opcua.py (asyncua, read-only subscriptions, security policy + certs), replay.py (prepare: DuckDB CSV → sorted Parquet; play: Parquet → MQTT at N×)
    ingest/      buffer.py (TimeSeriesStore protocol; TimescaleStore; InMemoryStore for tests), bus.py (internal MQTT publish), fanout.py (WS hub)
    detect/      base.py (Detector protocol), zscore.py, ewma.py, rules.py (threshold + counter-stall), stops.py (stop log), state.py (StackerState)
    incidents/   service.py (open/merge/close), timeline.py
    rag/         ingest.py (PDF/DOCX/XLSX/MD/TXT, size + type checks), chunk.py (asset/tag metadata), embed.py (local multilingual model via fastembed by default — alarm texts already mix English and German, and manuals are likely German; OpenAI-compatible optional; vector dimension set once in the migration), store.py (pgvector), search.py (citations)
    agent/       orchestrator.py (6 steps), procedure.py + procedures/stacker_rca.v1.yaml, runtime.py (LLM + deterministic), state.py (checkpoints),
                 causal.py (DoWhy gcm: graph from template, fit on reference window, attribute_anomalies with bootstrap CIs),
                 scoring.py (HT cross-check, ε-diagnosis fallback, combined confidence), causal_discovery.py (PC suggestions for review),
                 report.py (8D + 6M Ishikawa), llm.py (OpenAI-compatible client, context snapshot), prompts/*.sop.md, tools/registry.py
    approvals/   machine.py (state machine), service.py
    audit/       log.py (append-only, hash-chained rows)
    evidence/    video.py (VideoEvidenceProvider protocol + NullProvider — Phase 6 stub)
    api/         app.py, deps.py, ratelimit.py, routers/{assets,tags,stream,incidents,rca,actions,docs,stops,health}.py
    workers/     ingest_mqtt.py, collector_opcua.py
    demo.py      end-to-end fault-injection demo
  tests/  unit/  integration/  fixtures/ (small hand-made MAA samples, committed; *.csv stays ignored)
```

Libraries: FastAPI, Uvicorn, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async) + asyncpg + Alembic, aiomqtt, asyncua,
DuckDB + PyArrow (replay prepare), pandas/numpy, DoWhy + networkx, pypdf/pdfplumber, python-docx, openpyxl, fastembed,
pgvector, openai (SDK, pointed at OpenRouter), structlog, PyJWT, slowapi, pytest + pytest-asyncio + httpx.

### API (all JSON, Pydantic-validated, versioned under `/v1`)
`GET /health`, `GET /ready` · `GET /assets` (UNS tree + state) · `GET /tags?asset=` · `GET /series?asset=&tags=&from=&to=&step=`
· `WS /stream?token=` (tag batches, alarm/mode events, anomaly + incident events, state changes) · `GET /alarms?stacker=&hours=` (Phase 1 deviation: `stacker` and `hours` instead of `asset`, `from`, `to`; also `alarms/per-stacker`)
· `GET /alarms/top?stacker=&hours=24` · `GET /stops?stacker=` · `GET /incidents`, `GET /incidents/{id}`
· `POST /incidents/{id}/analyze` (rate limited, async job) · `GET /incidents/{id}/rca` · `GET /incidents/{id}/audit`
· `POST /actions/{id}/approve|reject|done|verify` (comment required on reject) · `POST /docs` (upload), `GET /docs`, `GET /docs/search?q=`.

### Auth between Next.js and rca-api
- Server-to-server REST (as built): Next.js holds no signing secret. After sign-in rca-api issues an opaque session bearer;
  route handlers forward it, and rca-api resolves the principal and its permissions (`src/rca/core/permissions.py`) on every
  call. `RCA_SHARED_SECRET` lives only in rca-api and rca-jobs (stream tokens and run tokens).
- Browser WebSocket: `GET /api/rca/stream-token` returns `{token, url}` — a 60 s token for the signed-in user and the
  stream URL from the server-side `RCA_WS_PUBLIC_URL` (read at runtime; a `NEXT_PUBLIC_` value would be frozen into the
  Docker image at build time). `useRcaStream` connects with it and reconnects with a fresh token.

### Approvals (no plant writes)
An action is a task for a person (SOP step, maintenance job, check). States: `proposed → pending_approval → approved | rejected
→ done → verified` (verified = the stop did not recur within a set window, or an engineer confirms). Each transition stores
who, role, when, comment. Operators and engineers approve; admins manage users only. The UI shows a permanent
"Read-only — no PLC writes" badge.

## 7. Next.js changes

```
app/dashboard/(workspace)/plant/
  page.tsx                        Stacking area overview (all 32 tiles; only stacker 7 clickable; Live/Replay badge; priority-stop banner)
  stackers/[stacker]/page.tsx     Stations A/C/D/E, health, active anomalies (404 outside RCA scope)
  trends/page.tsx                 Multi-tag chart: recharts Line + ReferenceArea anomaly bands + Brush zoom
  alarms/page.tsx                 Alarm journal (filter by stacker/station/class/time)
  incidents/page.tsx              Incident list
  incidents/[id]/page.tsx         Tabs: Timeline · Causal graph · Root causes · Report (8D/Ishikawa) · Action · Audit
  documents/page.tsx              Upload, index status, search with citations
app/api/rca/[...path]/route.ts    BFF proxy: session + role check per method/path, mints JWT, forwards
app/api/rca/stream-token/route.ts Short-lived WS token
lib/rca/api-types.ts              Generated from rca-api OpenAPI (openapi-typescript), committed
lib/rca/client.ts                 Typed server-side client
lib/rca/roles.ts (+ test)         Who may do what (pure, tested with node --test)
lib/rca/status.ts (+ test)        Tile/state labels and colour token mapping
hooks/use-rca-stream.ts           WebSocket hook (token refresh, backoff, typed events)
components/plant/                 stacker-grid, alarms-per-stacker, top-alarms, priority-stop-banner, trend-chart,
                                  incident-timeline, causal-graph (@xyflow/react), root-cause-card, rca-report,
                                  action-panel (Approve/Reject + comment + confirm AlertDialog), audit-table, doc-upload, doc-search, readonly-badge
```

- Sidebar: new "Plant" group (Overview, Live trends, Incidents, Alarm journal, Documents) in `components/dashboard/app-sidebar.tsx`.
- Roles: `users.role` becomes `admin | engineer | operator`; the `member` role is removed (decided 2026-12-07). A data
  migration sets every existing `member` to `operator`, and the column default becomes `operator`. `admin` stays because
  it manages users (`create-admin`, setup wizard, Settings → Users). `lib/auth/policy.ts` (`Role`, promote/demote between
  all three), `users-table.tsx`, `add-user-dialog.tsx`, `settings/users/actions.ts` (`isRole`), `db/schema.ts` and
  `policy.test.ts` updated; `requireRole(...roles)` in `lib/session.ts`. Operators and engineers keep everything a member
  could do today (agents, apps, widgets).
- Permission matrix (`lib/rca/roles.ts`, enforced again in rca-api):

  | Action | operator | engineer | admin |
  |---|---|---|---|
  | View plant pages, trends, incidents, reports, audit | ✓ | ✓ | ✓ |
  | Confirm or dismiss a detected stop; confirm a root cause | ✓ | ✓ | — |
  | Approve / reject an action; mark it done | ✓ | ✓ | — |
  | Trigger (re-)analysis | ✓ | ✓ | — |
  | Mark an action verified (must differ from the approver) | — | ✓ | — |
  | Upload / delete documents | — | ✓ | ✓ |
  | Manage users | — | — | ✓ |

  The stacker template is a file in the repo, changed through review, not in the UI.
- Status colours: four tokens (`--status-running`, `--status-stopped`, `--status-suspended`, `--status-unknown`) in
  `app/globals.css`, light and dark, contrast-checked. Large text and icons on tiles, never colour alone.

## 8. Infrastructure

`docker-compose.yml` at the repo root:
- `db` — `timescale/timescaledb-ha:pg17` (TimescaleDB + pgvector); one database `blyzk`, schemas `public` and `twin`, roles per "Data ownership" (least privilege).
- `mosquitto` — dev broker (password file + optional TLS listener); not used when pointing at Cybus.
- `opcua-sim` — IndustriAgents mock plant, built by `infra/opcua-sim/Dockerfile` from commit `57797962` (MIT), profile `opcua`.
- `ingest-mqtt`, `collector-opcua` (profile `opcua`), `rca-api`, `replay` (profile `replay`), `web` (Next.js production build; not built in Phase 1: Next.js runs on the host with `npm run dev`).

Env (both `.env.example` files updated, no secrets committed):
- Next.js: `RCA_API_URL`, `RCA_WS_PUBLIC_URL` (`RCA_SHARED_SECRET` is not a Next.js variable: it signs run and stream tokens inside rca-service only).
- rca-service: `RCA_DATABASE_URL`, `RCA_SHARED_SECRET`, `MQTT_HOST/PORT/USERNAME/PASSWORD/CLIENT_ID/TOPICS/TLS_CA/TLS_CERT/TLS_KEY`,
  `OPCUA_ENABLED=false`, `OPCUA_ENDPOINT`, `OPCUA_SECURITY_POLICY`, `OPCUA_CLIENT_CERT/KEY`, `OPCUA_SERVER_CERT`, `OPCUA_USERNAME/PASSWORD`, `OPCUA_NODES_FILE`,
  `TWIN_OVERVIEW_SCOPE`, `TWIN_RCA_SCOPE`, `TWIN_SOURCE_MODE=live|replay`, `RETENTION_DAYS=30` (was 14; changed 2026-12-07),
  `RCA_LLM_BASE_URL=https://openrouter.ai/api/v1`, `RCA_LLM_API_KEY`, `RCA_LLM_MODEL`, `RCA_EMBEDDINGS=local`,
  `DOCS_STORAGE_DIR`, `UPLOAD_MAX_MB=25`, `ANALYZE_RATE_LIMIT=6/minute`.

## 9. Phases (commit per phase; app builds at every step)

| Phase | Delivers | Tests |
|---|---|---|
| 1 | rca-service skeleton (settings, logging, health, Alembic), models, MAA parser, replay prepare/play, ingest-mqtt → Timescale + bus, OPC UA adapter (off) + simulator, `/assets`, `/tags`, `/series`, `/alarms`, `WS /stream`, Compose; Next.js BFF + token route + typed client + `useRcaStream`; **Overview** (tiles, alarms per stacker, top 5 alarms) and **Live trends** | MAA parser on fixtures; alias map; timestamp rule; replay ordering; OPC UA read against simulator; WS auth; `node --test` for roles/status helpers |
| 2 | Detectors (z-score, EWMA, rules, counter-stall), stop log, stacker state, incidents (open/merge/close), priority-stop banner, alarm journal, incident list + timeline | Detector unit tests; stop detection on a replay slice of stacker 7; incident merge rules |
| 3 | RAG: upload (type/size checks), parse, chunk with asset/tag metadata, local embeddings, pgvector, cited search; Documents page. Tested on public sample PDFs; RCA shows "No supporting documents yet" until PowerCo docs arrive | Parsing per format; citation page numbers; upload rejection cases |
| 4 | RCA agent (6 steps), DoWhy causal ranking, 8D/Ishikawa report via LLM with confidence and "insufficient evidence" path; causal graph, root-cause cards, report view | **Fault injection:** synthetic stacker-7 generator publishes MAA messages with an injected cause (e.g. E separator unwinding correction drifting → E separator tension deviates → correction motor limit alarm 51176 → stop); assert the injected node ranks top 3. LLM mocked in tests. **PowerCo engineer review** of the stacker causal-graph skeleton (graph exported as a readable table + picture) before real-data results are shown with normal confidence |
| 5 | Approvals state machine, roles migration + `requireRole`, audit trail (hash-chained) + Audit tab, rate limits, Action panel with confirm dialog | State machine transitions incl. illegal ones; role matrix; audit chain integrity |
| 6 | `VideoEvidenceProvider` interface + `NullProvider`; evidence slot in the report | Interface contract test |

`make demo-rca` / `scripts/demo-rca.ps1`: starts Compose, prepares a stacker-7 slice, runs the fault generator, waits for
the incident, triggers analysis, prints the top 3 causes and the report URL.

Phase 1 note: the fault-injection test in the original brief used the OPC UA mock plant. That plant is a generic process
(conveyor, tanks), not a stacker, so the top-3 test uses the synthetic stacker generator instead; the mock plant tests the
OPC UA adapter.

## 10. Patterns reused from the reference repos

We write our own code from these patterns. If a file is ever copied or adapted, it keeps its SPDX header plus a
"modified by blyzk" note, and it is listed in `THIRD_PARTY_NOTICES.md`.

**NVIDIA Multi-Agent Intelligent Warehouse (Apache-2.0, v2.1.1)**
| Pattern | Source in their repo | Where it lands |
|---|---|---|
| RCA steps as a YAML procedure: each step lists allowed tools, required evidence and a completion validator | `agents/sops/**/*.v2.yaml`, `maiw_agents/sop_engine/engine.py`, `validators.py` | `agent/procedures/stacker_rca.v1.yaml`, `agent/procedure.py` |
| Runtime interface that separates reasoning from governance; a deterministic runtime for tests | `maiw_agents/contracts/runtime.py`, `runtime/deterministic.py` | `agent/runtime.py` (LLM runtime + deterministic test runtime) |
| Procedure checkpoints with revision numbers; finished runs can't reopen | `sop_engine/state_store.py` | `agent/state.py` (Postgres rows, not JSON files) |
| Typed action proposal with risk level and idempotency key | `maiw_decision/proposal.py` | `approvals/models.py` |
| Approval states with TTL and single use | `maiw_decision/approval.py`, `models.py` | `approvals/machine.py` (extended with done/verified; stored in SQL, not memory) |
| One orchestrator is the only code that crosses the trust boundary | `apps/api/maiw_api/copilot/orchestrator.py` | `approvals/service.py` is the only writer of action state |
| Audit record per decision; append-only ledger | `maiw_decision/audit.py`, `JsonFileGovernanceInbox` | `audit/log.py` (append-only, hash-chained table) |
| Snapshot of the exact context sent to each model call | `OperationalContextSnapshot` | `agent/llm.py` stores prompt inputs per call in the audit log |
| Capability → MCP server registry; per-domain circuit breakers and deadlines | `maiw_mcp/registry/registry.py`, `circuit_registry.py`, `deadline.py` | `agent/tools/registry.py` (on-demand agent tools) and breakers around connectors and the LLM |
| Rate-limit middleware with a fail-open / fail-closed setting | `src/api/services/security/rate_limiter.py` | `api/ratelimit.py` (in-process, fail-closed on agent endpoints) |

Not taken: the Nemotron-only model gateway, NIM clients, NeMo Guardrails, NemoClaw, Milvus/Kafka/Redis, the legacy LangGraph planner.

**AWS sample manufacturing RCA agent (MIT-0)** — it has three SOP-driven steps, a 5-category fishbone, no real 8D and only
high/medium/low likelihood. We take the steps and the verification rule, and add what it lacks.
| Pattern | Source | Where it lands |
|---|---|---|
| Each step's system prompt is an SOP markdown with MUST/SHOULD rules and a JSON output contract | `app/RCAAgent/sops/*.sop.md`, `prompts/sop_loader.py` | `agent/prompts/*.sop.md`, outputs validated by Pydantic |
| Step 1 problem definition: split time into a **reference** window (before) and a **study** window (incident); stop if scope is missing | `sops/step1-problem-definition.sop.md` | Orchestrator steps 1–2 (normal window rule in section 5) |
| Step 2 candidates from source groups (changes, quality, equipment/maintenance, materials, history), ranked by timing, evidence strength and recurrence, nothing eliminated yet | `sops/step2-root-cause-analysis.sop.md` | Step 4: groups = process values, alarms, mode/operator actions, material lots (types 49/51/55), documents, past incidents |
| Step 3 verification: compare reference vs study per cause → **RETAINED / ELIMINATED**, "if uncertain, retain", with what was compared and why | `sops/step3-verification.sop.md` | Step 4b, before the report |
| Cause ids (`PC-001`), category and source kept on every cause | `state/investigation_state.py` | `RootCauseCandidate` |
| One step per call, resumable, review between steps | `graph/interrupt_hook.py`, `main.py` | Procedure checkpoints (above) |

Added by us: full **6M** (Man, Machine, Method, Material, Measurement, Environment), a numeric confidence, and an 8D
structure where the twin drafts D2 (problem), D3 (containment proposal), D4 (root cause), D5 (corrective action proposals)
and D7 (prevention ideas); D1, D6 and D8 are filled in by people.

**Salesforce PyRCA (BSD-3, last code change 2023-09, pins scikit-learn < 1.2)** — not a dependency; we reimplement the small pieces.
| Pattern | Source | Where it lands |
|---|---|---|
| Domain rules for the graph: root nodes, leaf nodes, forbidden and required edges | `pyrca/utils/domain.py`, `applications/example/configs/domain_knowledge.yaml` | `causal:` section of `config/stacker.yaml` |
| PC discovery constrained by those rules, PDAG→DAG and cycle checks, to propose missing edges for engineer review | `graphs/causal/base.py`, `pc.py` | `agent/causal_discovery.py` (offline suggestion only, never silently merged) |
| HT scorer: regress each node on its parents, standardized residual in the study window, closed-form confidence | `analyzers/ht.py` | `agent/scoring.py` cross-check next to DoWhy `attribute_anomalies`; agreement raises confidence |
| ε-diagnosis as a no-graph fallback | `analyzers/epsilon_diagnosis.py` | Used when the graph can't be fitted |
| Random-walk paths for the propagation story | `analyzers/random_walk.py` | Causal-graph view highlights the path |
| Windowed sigma detector | `outliers/stats.py` | `detect/zscore.py` variant |
| Simulation harness with Recall@k | `simulation/data_gen.py`, `utils/evaluation.py` | Fault-injection tests report Recall@1 and @3 |

**IndustriAgents OPCUA-MCP (MIT, pinned at `57797962`)**
- The mock plant is one file (`packages/mock-server/opcua_local_server.py`) on `asyncua>=2.1,<2.2`. There is no Dockerfile
  upstream, so `infra/opcua-sim/Dockerfile` fetches that file from the pinned commit into `python:3.13-slim` and starts it
  with `--endpoint opc.tcp://opcua-sim:4840/freeopcua/server/`, so the advertised address works inside Compose.
- Node ids are numeric in ns=2 (Temperature `i=3`, Pressure `i=4`, FlowRate `i=5`, MotorSpeed `i=10`, SystemMode `i=19`, …).
  `OPCUA_NODES_FILE` maps node ids to tags and asset paths, which is the same mechanism used later for Cybus or Beckhoff nodes.
- The plant has no fault hooks. Integration tests raise faults with a **test-only** writer (`tests/integration/opcua_fault.py`,
  writes `EmergencyStopCommand` and similar to the simulator). The `rca` package itself contains no OPC UA write call;
  a unit test fails if `write_value`/`call_method` appears under `src/`.
- Our env names follow theirs: `OPCUA_SECURITY_POLICY`, `OPCUA_SECURITY_MODE`, `OPCUA_CLIENT_CERT/KEY`, `OPCUA_SERVER_CERT`
  or `OPCUA_SERVER_TRUST_STORE` + `OPCUA_SERVER_APPLICATION_URI`, `OPCUA_USERNAME/PASSWORD`.
- Their audit record (JSON Lines, `schema_version`, `call_id`, `decision`, never the written value) is the model for our audit entry fields.

**IndustriAgents MQTT-MCP (MIT)** — Sparkplug B is not used in the pilot. Taken: the write-gate idea (writes only through an
explicit env flag, never from an auto-loaded `.env`). In our case the Cybus client is subscribe-only by construction: the
connector exposes no publish method, and the internal bus uses a separate client to the local broker only. A later Sparkplug
connector would reuse their topic layout (`spBv1.0/{group}/{type}/{node}[/{device}]`) and protobuf decoding.

**NVIDIA VSS (Apache-2.0)** — interface only (Phase 6): `VideoEvidenceProvider.search(query, start, end, cameras, top_k) ->
[VideoClip{clip_id, camera_id, start, end, score, thumbnail_url, summary?}]` mirrors VSS's search tool fields;
`summarize(camera_id, start, end) -> VideoSummary{text, start, end}` mirrors `/v1/stream_summarize`. `NullProvider` returns empty results.

PyRCA treats every timestamp as independent. Stacker faults lead the alarm by seconds to minutes, so our features are
resampled (1 s) with lagged parent windows; the lag search range lives in the template.

## 11. Licences and attribution

Checked 2026-12-07 from each repo's LICENSE file: Warehouse Apache-2.0 (no NOTICE file), OPCUA-MCP MIT, MQTT-MCP MIT,
AWS sample MIT-0, PyRCA BSD-3, VSS Apache-2.0 (plus a separate data licence we don't use), DoWhy MIT.

`THIRD_PARTY_NOTICES.md` at the repo root lists every permissive source we adapt from: NVIDIA Multi-Agent Intelligent
Warehouse (Apache-2.0: orchestration + approval pattern), IndustriAgents OPCUA-MCP and IndustriConnect (MIT: mock plant,
read-only profile ideas), DoWhy (MIT, dependency), Salesforce PyRCA (BSD-3: ideas only, not a dependency), AWS sample RCA
agent (MIT-0: 8D/Ishikawa step structure only, no Bedrock), NVIDIA VSS (Apache-2.0: interface shape only). Copied code
keeps its header. No code from non-permissive sources.

## 12. Risks
- **Real Cybus topics and auth are unknown.** Topic patterns and TLS are config; the parser keys on the MAA envelope, not the topic.
- **Thin or noisy signals.** Info alarms dominate; type-46 limits are 0. Detection baselines come from the data; the agent must say "insufficient evidence" rather than guess.
- **Causal graph is a skeleton without the NodeSet XML.** Built from tag names and the template; replaced when engineering files arrive.
- **No labelled causes in the CSV.** Accuracy is proven on synthetic faults only until operators confirm real causes.
- **Clock skew** between `orig_ts` and `gateway_ts` can misorder events; rule in section 5.
- **Laptop resources.** Full replay of all stackers is ~330k msg/h; overview scope ingests alarms + mode only for other stackers.
- **Causal graph quality.** Until the PowerCo engineer has reviewed the skeleton, real-data reports carry a "graph not reviewed" note.
- **Data leaving the laptop.** LLM prompts carry alarm texts, tag summaries and document excerpts to OpenRouter. Embeddings are local by default.
- **Scheduled widget updates** run in the `rca-jobs` container, which calls the web app over the Compose network (`JOBS_TARGET_URL`); no public URL is needed (CloudHike is gone).
- **Role change** touches sign-in-adjacent code and migrates `member` rows; covered by `policy.test.ts` updates and a `roles.test.ts` matrix test. The migration is an Alembic revision run by the `migrate` service (`db:push` and Drizzle are gone).

## 13. Decided in conversation (2026-12-07)
Pilot laptop, everything local in Docker Compose · OpenRouter for the LLM · Composio stays · Cybus Connectware is the only
pilot connection, MQTT carrying the same MAA envelope as the CSV · CSV replay for dev · OPC UA adapter ready, off · Stacker 7 pilot (switched from 13 after the data comparison; user asked for the best RCA case),
design scales to all stackers · Overview shows all stackers, only 7 clickable · blyzk navbar, colours and themes ·
Success = 50% less downtime through faster root cause, no baseline period · Firewall allows Cybus + internet together ·
A PowerCo engineer reviews the causal graph · Documents: build and test the pipeline, wait for real PowerCo docs (option B) · Python side: option A ·
Native MQTT and OPC UA clients, not MCP · Roles `admin` / `engineer` / `operator`, `member` removed ·
One database `blyzk`, Alembic only; FastAPI becomes the only database client in a follow-up plan after Phase 2 (before Phase 5).

## 14. My calls (correct any)
roles `admin` / `engineer` / `operator` with `member → operator` migration, and the permission matrix in section 7 · stop = PackML state leaves Execute (counter stall as fallback), not alarms · multilingual local embeddings · no write flag (no write path exists) · approved action = human task · incident triggers in section 5 ·
twin's own stop log as the downtime baseline, operators confirm causes · one Postgres server and one database (`blyzk`), plant tables in schema `twin` (decided in Phase 1; no separate `twin` database) ·
30-day retention (user, 2026-12-07) · English UI, strings in one place · local embeddings · direct protocol clients instead of MCP for ingest ·
synthetic stacker generator for the top-3 test · `@xyflow/react` for the causal graph · `openapi-typescript` for TS types.

## 15. Left to the builder
Exact detector parameters, chunk sizes, prompt wording, table indexes, component internals, retry/backoff values,
and test fixture contents — within the contracts above.
