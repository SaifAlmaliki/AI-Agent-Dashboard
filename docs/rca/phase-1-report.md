# Phase 1 report: read-only plant twin

Date: 2026-12-07 · Commits: `76b323b..173b7a5` (Tasks 1 to 15 and 11b) plus the docs commit `docs(rca): phase 1 complete`.
Plan: [PLAN.md](PLAN.md). Task plan: [phase-1-plan.md](phase-1-plan.md).

Phase 1 delivers a working read-only knowledge twin on a laptop: recorded plant data (19 Nov 2026) flows through a local
broker into TimescaleDB, and the Next.js app shows the stacking area overview, the pilot stacker 7 and live trends.
What keeps it read-only: no write code path exists in `src/` (no OPC UA write or call, no publish to the source broker); the
source clients (`connectors/mqtt.py`, `connectors/opcua.py`) are subscribe/read-only by construction; the internal bus and the
replay only accept local broker hosts (`mosquitto`, `localhost`, `127.0.0.1`, `::1`) unless `TWIN_ALLOW_NONLOCAL_BUS=1` is set in
the process environment; and a tripwire test (`tests/unit/test_no_plant_writes.py`) fails on write calls, stray `.publish(`,
asyncua imports outside the OPC UA connector and MQTT clients outside the three allowed modules. A reviewer should still check
the source account on the plant side is read-only.

## What changed

**rca-service** (`services/rca-service`, Python, FastAPI)
- Settings, logging, source clock, JWT auth (`src/rca/core/`). "Now" is the wall clock in `live` mode and the latest ingested event time in `replay` mode.
- MAA parser with tag aliases, scope filter and the timestamp rule (`connectors/maa.py`); read-only MQTT source (`connectors/mqtt.py`); CSV replay `prepare` / `play`, which only publishes to a local broker and refuses the live one (`connectors/replay.py`, `core/local_only.py`).
- Read-only OPC UA client (browse, read, subscribe; `connectors/opcua.py`) and a simulator image (`infra/opcua-sim`). Off by default.
- TimescaleDB store (`ingest/timescale.py`), internal MQTT bus and WebSocket hub with a per-client queue that drops the oldest message (`ingest/bus.py`, `ingest/hub.py`).
- PackML-based stacker state: running, stopped, suspended, unconfirmed (`detect/state.py`, config in `config/stacker.yaml`).
- API `/v1`: `health`, `ready`, `meta`, `assets`, `tags`, `series`, `alarms`, `alarms/per-stacker`, `alarms/top`, and `WS /v1/stream` (`api/`). Contract exported to `openapi.json`.
- Workers: `ingest_mqtt`, `collector_opcua`, `bus_consumer` (`workers/`).

**Database and infrastructure**
- One database `blyzk`: schema `public` (app tables, Alembic branch `app`, migration 0002) and `twin` (plant tables, branch `twin`, migration 0001, TimescaleDB). Roles `blyzk_owner` (migrations), `twin_app` (rca service), `blyzk_app` (Next.js, interim). drizzle-kit removed (`infra/db/*`, `alembic/`).
- `docker-compose.yml`: db, mosquitto, migrate, rca-api, ingest-mqtt, replay profile, opcua profile. Every port binds to 127.0.0.1. One env file per container under `infra/env/` (secrets split).
- `scripts/dev-replay.ps1`, `Makefile`, `THIRD_PARTY_NOTICES.md`.

**Next.js**
- `lib/rca/`: generated API types, token minting (shared JWT test vector), typed client, BFF path allowlist, status helpers, copy, stream reducers, trends helpers.
- `app/api/rca/[...path]` (GET-only BFF) and `app/api/rca/stream-token`.
- `hooks/use-rca-stream.ts` (WebSocket with backoff and fresh tokens), `hooks/use-polled-json.ts`.
- `components/plant/*` and the routes `/dashboard/plant`, `/dashboard/plant/stackers/[stacker]`, `/dashboard/plant/trends`; sidebar group "Plant", header title.

## How to run it

1. Docker Desktop running. Copy the `*.env.example` files (`infra/env/`, `services/rca-service/.env.example`) and replace every `REPLACE_ME`; `scripts\dev-replay.ps1` does the copy and stops while a placeholder remains.
2. `scripts\dev-replay.ps1` (Windows) or `make replay` in `services/rca-service`: starts db, mosquitto, migrate, rca-api, ingest-mqtt, then the replay (default 10x; `-Speed 30` for faster). First run builds `data/replay/stacking.parquet` from the CSV in `nov 19 all signals/` (minutes).
3. Next.js: in the root `.env` set `DATABASE_URL` (role `blyzk_app`), `RCA_API_URL=http://127.0.0.1:8080`, `RCA_WS_PUBLIC_URL=ws://127.0.0.1:8080/v1/stream`, `RCA_SHARED_SECRET` (same as `services/rca-service/.env`). Then `npm run dev`, sign in, open **Plant**.
4. API by hand: `$t = docker compose exec -T rca-api python -m rca.core.auth dev-token`, then `curl.exe -H "Authorization: Bearer $t" http://127.0.0.1:8080/v1/meta`. Tokens live 60 seconds.
5. Reset only the plant data: `make reset-twin` or the `TRUNCATE` in the service README, then `docker compose restart rca-api` (it holds states in memory). Never `docker compose down -v` on a stack with app data.

## Changes after the final review

One fix wave on top of `a41f988` (`git log a41f988..`):
- **Warm-up**: the tracker is seeded from the store with retries (1 s to 30 s backoff) and again on every bus (re)subscribe, merging by timestamp so newer in-memory state wins. One bad event is logged and counted, it no longer restarts the subscription. Checked by hand: db stopped, rca-api restarted, db started 20 s later: `warm_failed` retries, then the states came back without restarting rca-api.
- **Live pages**: a connection indicator (icon and text) on the overview, stacker and trends pages; after the socket has been down longer than `meta.freshness_s` the tiles show "No data" with a note; a `lagged` notice reconnects to get a fresh `hello`.
- **Read-only guarantees**: bus and replay publish only to local hosts (override `TWIN_ALLOW_NONLOCAL_BUS=1` in the process environment); the tripwire test also covers `.publish(`, asyncua imports, more asyncua write names and MQTT client construction. `BusPublisher.publish` is now `send`.
- **Secrets**: `MQTT_*` live in `infra/env/ingest.env`, `OPCUA_*` in `collector.env`, `REPLAY_BROKER_*` in `replay.env`. `rca-api` no longer sees any of them.
- **Alarm timestamps** follow the 300 s skew rule; tag times never move the clock or `last_seen` more than 300 s ahead of their gateway time.
- Hypertables use 1-day chunks (migration 0003, branch `twin`; 0001 is unchanged and new chunks only), ingest writes time out after 10 s, a dead ingest task ends the container, and the Plant sidebar group needs `RCA_API_URL`.
- Documentation: one database (`blyzk`, schema `twin`), no `web` container in Phase 1, `/alarms` takes `stacker` and `hours`, one ingest instance per broker (fixed MQTT client id), restart rca-api after `make reset-twin`.

## Test results (2026-12-07, final review fixes)

| Check | Result |
| --- | --- |
| `uv run ruff check src tests` | All checks passed |
| `uv run pytest -q` (unit, no Docker) | 370 passed, 3 skipped, 28 deselected. The 3 skips are the integration modules that need the test containers; with them configured the unit run is 370 passed, 34 deselected |
| `uv run pytest -m integration -q` | 34 passed, 370 deselected (41 s) |
| `npm test` | 75 tests, 75 pass, 0 fail |
| `npx tsc --noEmit` | no errors |
| `npm run build` | succeeded; the three plant routes are listed as dynamic |

Integration setup: `twin-db-test` (TimescaleDB, 127.0.0.1:5433), `twin-mqtt-test` (Mosquitto without auth, 127.0.0.1:1884) and `twin-opcua-sim` (127.0.0.1:4840). The last two did not exist any more and were recreated as the service README describes (`docker run ... eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf`; the simulator image `blyzk/opcua-sim:dev` built with `docker compose --profile opcua build opcua-sim`, run as `twin-opcua-sim`).

## End-to-end facts (no browser; HTML and API checked headless)

Stack: db, mosquitto, rca-api, ingest-mqtt and the replay container (about 20 minutes into the replay, progress at 350 000 messages) were running. Next.js dev server started with the app env set in the shell, signed in with a session row I inserted for dev@example.com (deleted by id afterwards); the server was stopped.

| Request | Result |
| --- | --- |
| `GET /dashboard/plant` | 200, 110 KB. 32 stacker tiles ("32 mapped"), exactly 1 link (`/dashboard/plant/stackers/7`). Counts: Running 4, Stopped 3, Suspended 2, No data 23. Badges: "Replay · 19 Nov 2026", "Read-only — no PLC writes". Alarm reports per stacker: 31,072 in 24 h, highest stacker 03 (4,378). Top five alarms of stacker 7: 538, 537, 536, 114, 68 reports. |
| `GET /dashboard/plant/stackers/7` | 200, 84 KB. Status Suspended since 19 Nov 09:05 UTC, PackML state 2, mode 3, 19 active alarms, 6 stations (Anode feed, Cathode feed, C, D, E stacking, Machine) with 28 tag values, same two badges. |
| `GET /dashboard/plant/trends` | 200, 124 KB. Header "Stacker 7", range 1 h, 3 series (C, D, E separator tension), tag picker with the 28 tags by station, same two badges. The page says "Reconnecting…" in the server HTML, as expected before the socket opens. |

rca-api with a dev token:
- `/v1/meta`: `source_mode: "replay"`, `now: 2026-11-19T12:23:44Z`, `overview_stackers` 1 to 32, `rca_stackers: [7]`, `freshness_s: 300`, version 0.1.0.
- `/v1/assets`: 32 stackers: running 4, stopped 3, suspended 2, unconfirmed 23. Stacker 7: `suspended`, PackML 2 / mode 3, 19 active alarms, in RCA scope.
- `/v1/alarms/top?stacker=7&hours=24`: top alarm 38196 (station C, "duplex detection not enabled", info), 538 reports; then 48196 (D, 537), 58196 (E, 536), 42186 (D, "motor is in the wrong location", alarm, 114), 38211 (C, "unwinding action timeout", warning, 68).

The replay was already running, so I did not restart it (a restart would play the file from the start again); the "now" clock and the counts moved while I checked.

## Open decisions for you

1. **PackML Stopped (2) with Manual mode (3).** Today the mode rule wins and the stacker shows **Suspended**. Stacker 7 is in exactly this state in the replay. A PowerCo engineer should say whether a manual stop is Stopped or Suspended. It is a one-line change in `config/stacker.yaml` / `detect/state.py`.
2. **Chart palette.** The theme has five chart colours, all blue; series 6 to 10 reuse them with dashed lines. A wider palette needs new theme tokens (light and dark).
3. **Human browser check.** Not possible here. Please check:
   - Overview: live WebSocket updates (tiles and counts change, "freshness" text ticks, reconnect after stopping and starting rca-api); tooltip "Not in pilot" on the 31 disabled tiles; keyboard Tab reaches only tile 7 with a visible focus ring; 30 s polling of the alarm bars and top alarms; dark mode (status colours, heat strip, hatched tiles); 390 px width; sidebar group in collapsed icon mode and the mobile sheet closing; screen-reader reading of tiles and heat strips.
   - Stacker 7: station values change live; "Open trends" links open the right station.
   - Trends: lines render and move at 10x replay; UTC axis readable; tooltip shows time and each series; Brush drag shows the "paused" note and "Reset zoom"; changing range while zoomed; 11th tag is refused with the message; selection and range survive a reload and the URL updates without a reload or a second server request; sidebar "Live trends" click resets to defaults; stop rca-api to see the inline error and "Try again"; dark mode and 390 px (legend wrap, picker below the chart); dashed lines for series 6 to 10; keyboard use of the picker and chart; "Live updates on" / "Reconnecting…" text; hydration warnings in the console.
4. **OPC UA through the Cybus endpoint** is not decided. The client works against the simulator only; the real endpoint, security policy, certificates and a read-only account have to come from PowerCo / Cybus.
5. **Follow-up plan "Data access moves to FastAPI"** follows Phase 2 (re-sequenced 2026-12-07, because Phase 2 touches no Next.js tables): Next.js stops querying `public` through Drizzle, and `blyzk_app` goes away.

## Known limitations

- Only stacker 7 is analysed; the other 31 tiles show state only. `/api/rca/series` itself does not check scope for a signed-in user; the trends page does.
- Stop detection, anomaly detection, RCA, documents and approvals are later phases. There is no stop log yet.
- The trend chart has one Y axis, so tags with very different scales flatten each other. Tag names containing a comma cannot be selected (same as the API's `tags` parameter).
- The role `member` still exists and rca-api accepts it; it goes with the roles migration in Phase 5.
- The unavailable state of the plant pages returns HTTP 200 with an alert and a "Try again" link.
- The live source is untested: ingest was only run against the dev broker fed by the replay. Reconnect, backoff and bad-payload handling are covered by integration and unit tests.
- The re-warm after a bus outage restores PackML state, counters, mode and active alarms from the store, but it cannot clear an alarm whose "reset" message was lost (the store only returns active alarms); that tile count corrects itself at the next restart of rca-api.
- Replay data ends where the CSV ends; if the replay restarts at an earlier time, older live points are trimmed from the open trend chart.
