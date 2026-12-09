# rca-service

Read-only knowledge twin and root-cause-analysis backend for the stacking line. It listens to the plant (MQTT MAA
messages, optionally OPC UA), stores time series in TimescaleDB, tracks the PackML state of stackers 1 to 32 and serves
a JSON API and a WebSocket stream to the Next.js app.

**It never writes to the plant.** There is no OPC UA write or method call and no MQTT publish to the source broker in
this code. The internal bus and the CSV replay publish only to the local dev broker.

Plan and design: [`docs/rca/PLAN.md`](../../docs/rca/PLAN.md). Third-party licences: [`THIRD_PARTY_NOTICES.md`](../../THIRD_PARTY_NOTICES.md).

## Requirements

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/macOS) or Docker Engine with Compose v2. **Docker Desktop must be running** before any `docker compose` command.
- [uv](https://docs.astral.sh/uv/) for local runs, tests and the OpenAPI export.
- Free host ports `5432` (database), `1883` (dev broker) and `8080` (API). `4840` is used by the optional OPC UA simulator. All ports are bound to `127.0.0.1` only.
- For the replay: the CSV export in `nov 19 all signals/` at the repository root (git-ignored, about 5 GB).

## Setup

Every container gets its own secrets file, so no container sees a secret it does not need. Copy each `*.example` to the
same name without `.example` (the first run of `scripts\dev-replay.ps1` or `make up` does the copying for you) and
replace every `REPLACE_ME`:

| File (all git-ignored) | Holds | Seen by |
| --- | --- | --- |
| `infra/env/db.env` | `POSTGRES_PASSWORD`, `BLYZK_OWNER_PASSWORD`, `BLYZK_API_PASSWORD` | `db` only |
| `infra/env/mosquitto.env` | `MOSQUITTO_USERNAME`, `MOSQUITTO_PASSWORD` | `mosquitto` only |
| `infra/env/migrate.env` | `BLYZK_OWNER_PASSWORD` (`RETENTION_DAYS` only matters for a downgrade) | `migrate` only |
| `infra/env/api.env` | `BLYZK_API_PASSWORD` | `rca-api`, `rca-jobs`, `rca-detect`, `ingest-mqtt`, `collector-opcua`, `replay` |
| `infra/env/jobs.env` | `JOBS_SIGNING_SECRET` (the `web` container reads this file too; for `npm run dev` the same value goes in `.env.local`), optional `JOBS_TIMEOUT_SECONDS`, `JOBS_POLL_SECONDS`, `JOBS_MAX_RUNNING`. `JOBS_TARGET_URL` is set by `docker-compose.yml` (`http://web:3000`; `docker-compose.host-dev.yml` changes it to the host for `npm run dev`) | `rca-api`, `rca-jobs`, `web` |
| `infra/env/ingest.env` | `MQTT_*`: source broker host, login, TLS files | `ingest-mqtt` only |
| `infra/env/collector.env` | `OPCUA_*`: security policy, certificates, read-only account | `collector-opcua` only |
| `infra/env/replay.env` | `REPLAY_BROKER_*`: dev broker login for the replay | `replay` only |
| `services/rca-service/.env` | non-secret settings, `RCA_SHARED_SECRET` (at least 32 characters; signs rca-api's stream tokens and rca-jobs' run tokens, the Next.js app never holds it), `BUS_*` (dev broker login of the internal bus), `RETENTION_DAYS` | `rca-api`, `rca-jobs`, `rca-detect`, `ingest-mqtt`, `collector-opcua`, `replay` |

The source credentials (plant broker, OPC UA account) are kept out of `services/rca-service/.env` on purpose: `rca-api` is the
container the browser talks to, and it never needs them.

The same value must appear in these places: `BLYZK_OWNER_PASSWORD` in `db.env` and `migrate.env`; `BLYZK_API_PASSWORD` in
`db.env` and `api.env`; the dev broker password in `mosquitto.env` and in `MQTT_PASSWORD` (`ingest.env`, dev profile), `REPLAY_BROKER_PASSWORD`
(`replay.env`) and `BUS_PASSWORD` (`.env`).

Generate a value with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Use URL-safe characters for the
database passwords (the init script rejects anything else), because they end up inside database URLs. The placeholder
`REPLACE_ME` is shorter than 32 characters on purpose: an unedited `RCA_SHARED_SECRET` makes the service refuse to start.
`dev-replay.ps1` and `make up` stop while any of these files still contains `REPLACE_ME`.

Never commit these files; only the `*.example` files are in git.

Then, from the repository root:

```powershell
scripts\dev-replay.ps1            # Windows: starts the stack and the CSV replay
```

or on Linux/macOS from `services/rca-service`: `make replay`. Both run the same steps:

1. `docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt rca-detect rca-jobs`
2. `docker compose --profile replay up -d --build replay`

Check it:

```powershell
curl.exe http://127.0.0.1:8080/v1/health            # {"status":"ok"}
curl.exe http://127.0.0.1:8080/v1/ready             # {"db":true,"bus":true}
$body = '{"email":"you@example.com","password":"<your password>"}'
$token = (Invoke-RestMethod -Method Post -ContentType application/json -Body $body http://127.0.0.1:8080/v1/auth/sign-in).token
curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8080/v1/assets
```

The Next.js app is the `web` service (`infra/env/web.env`, http://localhost:3000), or runs on the host (`npm run dev` with the override file `docker-compose.host-dev.yml`, see PROJECT_SETUP.md 3.5) and reads `RCA_API_URL` and `RCA_WS_PUBLIC_URL`. It has no database login and holds no secret that signs tokens.

## What runs

| Service | Profile | Purpose |
| --- | --- | --- |
| `db` | | `timescale/timescaledb-ha:pg17`, `127.0.0.1:5432`, volume `blyzk-db`. First start (`infra/db/10-init.sh`, which runs `apply-roles.sh`) creates the one database `blyzk` and two login roles (`infra/db/roles.sql`, `infra/db/grants.sql`): `blyzk_owner` (owns the database and the schemas, runs the migrations) and `blyzk_api` (read/write on schemas `twin` and `public`; no DDL, no access to `alembic_version`; used by every backend program; the Next.js app has no database login). `CONNECT` is revoked from `PUBLIC`, and so is `CREATE` on `public`. The extensions `timescaledb` and `vector` are created by the superuser. |
| `mosquitto` | | Dev broker, `127.0.0.1:1883`, no anonymous access. The password file is generated at start from `MOSQUITTO_USERNAME` / `MOSQUITTO_PASSWORD`. |
| `migrate` | | One-shot `alembic upgrade heads` as `blyzk_owner`. Two independent branches: `twin` (`0001`, plant tables in schema `twin`, needs TimescaleDB) and `app` (`0002` app tables in `public`, `0005` their CHECK constraints, indexes and task dispatch columns; plain Postgres). The only login that can change the schema. |
| `rca-api` | | FastAPI on `127.0.0.1:8080`. |
| `ingest-mqtt` | | Subscribes to the source broker (read-only), writes time series, publishes events on the internal bus. |
| `rca-detect` | | The only writer of stops, incidents and anomalies (schema `twin`). Takes the advisory lock, catches up on the stored events after a start, then follows the internal bus and publishes incidents, anomalies and a heartbeat on it. Runs the retention job every hour. No ports; only one instance can run (see "Detection"). |
| `rca-jobs` | | The background-task worker. Every `JOBS_POLL_SECONDS` (15) it ends runs that died (running past `JOBS_TIMEOUT_SECONDS` + 60 s), queues due work (every widget whose update time has passed and every scheduled task that has come due, one run at a time per widget and per schedule; a one-time schedule is finished as soon as it is due; the first tick after an upgrade or an outage may queue all overdue widgets and schedules at once, and the cap below still limits how many run together) and hands queued tasks to the web app's run route (`POST {JOBS_TARGET_URL}/api/jobs/agent-tasks`, signed with `JOBS_SIGNING_SECRET`) while fewer than `JOBS_MAX_RUNNING` are running. A task the web app did not take is sent again after 60 s, three times at most, then failed. One instance at a time (advisory lock; a second one logs `jobs_lock_busy` and waits). No ports. |
| `web` | | The Next.js app (image from `Dockerfile.web`), `127.0.0.1:3000`. Calls `rca-api` at `http://rca-api:8080`; reads `infra/env/web.env` (optional file) and `jobs.env`. No database login. Started by `scripts\dev-replay.ps1` / `make up` once `web.env` has no `REPLACE_ME`. |
| `replay` | `replay` | Plays the CSV export into the dev broker. |
| `opcua-sim`, `collector-opcua` | `opcua` | IndustriAgents mock plant on `127.0.0.1:4840` and the read-only collector pointed at it. |

Passwords are read through `env_file`, never from the compose file. The backend containers get `BLYZK_API_PASSWORD`,
and `Settings` builds `RCA_DATABASE_URL` (role `blyzk_api`, host `DB_HOST`, default `db`) from it, so
`docker compose exec rca-api python -m ...` sees the same URL as the service. `migrate` builds `MIGRATION_DATABASE_URL`
(role `blyzk_owner`) from `BLYZK_OWNER_PASSWORD`. For commands you run on the host (`uv run alembic ...`, pytest) set
the URLs in your shell, not in a file. The database init script (`infra/db/10-init.sh`) runs only on an empty
volume. After changing a database password, change it in the env files and run
`docker compose up -d db` and `docker compose exec db sh /opt/blyzk-init/apply-roles.sh`.

### Adopt the new login on an existing volume

Volumes created before the data-access change have the logins `twin_app` and `blyzk_app`. Containers that are still running keep working with them until step 3 drops them, and the new images cannot start without
`blyzk_api`, so do all the steps in one go (your data stays; never `down -v`):

1. Generate a password (`python -c "import secrets; print(secrets.token_urlsafe(32))"`), put it as `BLYZK_API_PASSWORD` in
   `infra/env/db.env` (replacing `TWIN_APP_PASSWORD` and `BLYZK_APP_PASSWORD`) and in a new `infra/env/api.env`
   (copy `api.env.example`; delete `twin-app.env`).
2. `docker compose up -d db` recreates the container with the new environment and the new `apply-roles.sh` mount.
3. `docker compose exec db sh /opt/blyzk-init/apply-roles.sh` creates `blyzk_api`, grants it the two schemas, takes
   `public.alembic_version` away from it and drops `twin_app` and `blyzk_app`. Safe to run again.
4. `docker compose run --rm --build migrate` rebuilds the image (so `alembic/env.py` re-applies the grants after every
   upgrade) and checks the migrations.
5. `docker compose up -d --build` restarts the services with the new login.
6. The Next.js app needs nothing: it has no database login. Delete any `DATABASE_URL` / `DIRECT_URL` line left in its `.env` or `.env.local`.

> **Warning: `docker compose down -v` deletes the whole database volume.** `blyzk-db` holds the app data too (users,
> sessions, dashboards, agents, widgets), not only the plant time series. Do not use `-v` to reset the twin; use
> `make reset-twin` (see "Replay"). Removing the volume is only for one case: the **first start failed** during
> `10-init.sh` (a wrong or `REPLACE_ME` password, say), which leaves a half-initialised volume that the init script
> will not retry. Fix the env file, then `docker compose down -v` and start again. That is safe only while no app data
> exists yet, so never do it on a stack you already signed in to.

**Old `twin-db` volume.** Earlier versions of this stack used two databases (`twin`, `blyzk`) in a volume called
`twin-db` (Compose project prefix included, for example `ai-agentic-dashboard_twin-db`). The new stack uses a fresh volume
`blyzk-db` and leaves the old one alone. Once you do not need the old data, remove it with
`docker volume rm ai-agentic-dashboard_twin-db` (check the exact name with `docker volume ls`).

## Replay

`TWIN_SOURCE_MODE=replay` (the default in `.env.example`) makes the service treat the dev broker as the source.
Every event is tagged with its source, and `/v1/meta` reports `source_mode`.

- The first `replay` run filters the stacking rows of the CSV and writes `data/replay/stacking.parquet` (takes minutes, needs the CSV). Later runs reuse it.
- Playback speed: `REPLAY_SPEED` (default `10`) from the shell or the root `.env`, for example `$env:REPLAY_SPEED=30; docker compose --profile replay up -d replay` or `make replay SPEED=30`. The pause between two messages is capped at 5 s.
- Another CSV file name: `REPLAY_CSV` (default `_Clone__MAA_Query.csv`, looked up in `nov 19 all signals/`).
- "Now" in replay mode is the latest ingested event time, so the UI shows the 2026-11-19 data as current.
- The recording covers 19 Nov 2026 06:11 to 12:23 UTC (720,776 messages, not a whole day). At 10x the replay takes about 50 minutes and then exits (`replay_done`). The source clock stops at 12:23:44, so an incident that was open at that point stays open until new data arrives.
- Replay refuses to publish unless `TWIN_SOURCE_MODE=replay` and `REPLAY_BROKER_HOST` is a local broker (`mosquitto`, `localhost`, `127.0.0.1`, `::1`); it also refuses a host equal to `MQTT_LIVE_HOST`. The internal bus publisher has the same local-only rule for `BUS_HOST`. To use another host on purpose (a lab broker, never the plant), set `TWIN_ALLOW_NONLOCAL_BUS=1` in the process environment; it is not read from `.env`.
- Stop it with `docker compose --profile replay stop replay`. To replay from the start, stop rca-detect and rca-api (they keep state in memory, and rca-detect would write into the tables while you empty them), empty only the plant tables, then start them again and run the script:

  ```powershell
  docker compose stop rca-detect rca-api
  docker compose exec db psql -U postgres -d blyzk -c "TRUNCATE twin.tag_points, twin.alarm_events, twin.mode_events, twin.tag_names, twin.stops, twin.incidents, twin.anomalies"
  docker compose start rca-detect rca-api
  ```

  or `make reset-twin` on Linux/macOS (the same three steps). Dismissals are deleted with the incidents; users, dashboards and agents stay. **Never `docker compose down -v` for this: it deletes the app data too.**

Run the steps by hand with uv (stack must be up): `uv run python -m rca.connectors.replay prepare --csv <csv> --out data/replay/stacking.parquet`, then `... play --file data/replay/stacking.parquet --speed 10`. The host reaches the broker on `127.0.0.1:1883`, so set `REPLAY_BROKER_HOST=127.0.0.1` for that.

## Detection (rca-detect)

`rca-detect` is the only process that writes `twin.stops`, `twin.incidents` and `twin.anomalies`; rca-api only reads them
(and writes one thing: a dismissal). It holds a Postgres advisory lock (key `0x52434144`) for as long as it runs, so a second
instance, or a recompute, cannot write at the same time. If it loses the lock connection it exits and Docker restarts it.

- **Start-up:** the lock check and the heartbeat start first. It waits for the bus connection, then replays the stored events from 10 min before the newest stored stop (from 70 min before the last event of a stacker without stops), and never from later than 29 min (1,740 s) before the stacker's last event, so a late alarm stored for an older stop after rca-detect last wrote it is applied too. Events are read up to `now` plus 5 min (a stacker's PLC clock may lead the gateway). So a stop that happened while it was down is recorded; then it follows the bus. Events that arrived during the catch-up are fed afterwards; duplicates are dropped. If another process holds the lock it logs `detect_lock_busy` and exits with code 1 (Docker retries).
- **Bus gaps:** the bus is QoS 0. After every reconnect rca-detect replays the stored events from the start of the outage minus 25 min (`LATE_ALARM_REACH`, 1,500 s: an alarm stamped that long before the outage may only now be stored), up to `now` plus 5 min, before it feeds the next live message, so a stop that happened while the subscription was down is still recorded (`reconnects`, `gap_catch_ups` in `detect_stats`). While the bus is down, or a heal is pending, the 5-s tick is paused; if the bus never connects (`detect_bus_not_connected`) it never runs, and nothing is detected live anyway.
- **Heartbeat** on the bus every 30 s (not stored). A `detect_stats` line is logged every 60 s.
- **Retention** runs every hour: raw data, stops, incidents and anomalies older than `RETENTION_DAYS` (30) **of source time**
  are dropped. In replay mode that is the newest replayed event, and nothing is deleted before the first event was seen.
- **Recompute** rebuilds one stacker's stops, incidents and anomalies that *started* in a time range from the stored events
  (it reads on past `--to` up to the newest stored event, so a stop or incident that straddles `--to` is rebuilt with its
  final state). Stops after `--to` are not touched and keep their stored incident links, so after a change of
  `config/stacker.yaml` recompute the whole affected period, not a sub-range. Stop rca-detect first, so the lock is free:

  ```powershell
  docker compose stop rca-detect
  docker compose run --rm rca-detect python -m rca.workers.detect recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-19T06:00:00Z
  docker compose start rca-detect
  ```

  Use `run`, not `exec`: the container entrypoint builds the database URL, and `exec` skips it. It prints the number of stops, short stops, incidents and anomalies it wrote and how many dismissed incidents it kept
  (same first stop, so same id) or dropped (their events are gone). While rca-detect runs it prints
  `stop rca-detect first (docker compose stop rca-detect)` and exits with code 2. Nothing is published on the bus, so
  restart rca-api afterwards if the UI should show the new rows at once.

  Two limits of a recompute. It **assumes nobody dismisses an incident while it runs**: it reads the dismissals and
  deletes the rows in separate transactions (one transaction cannot span the replay), so a dismissal made in between is
  lost with the deleted row, and a dismissal attempted while the rows are gone gets a 404; run it at a quiet time.
  And for a stacker that is still silent at the end of the data it ticks only up to that stacker's last event, not to the
  end of the range, so the time that a live run would have spent waiting after the silence (to resolve an ended
  incident, to mark `data_gap`) is not counted.
- **Live and recompute give the same rows.** Recompute reads the stored events in event-time order, the live path in
  arrival order, and both decide on the same data: each stacker's own clock (its newest tag-point time, kept moving
  while it is quiet; another stacker's PLC offset never enters), one order for points with the same timestamp, and
  alarms attached to stops by their own timestamp (an alarm keeps its time when it is at most 20 min older than its
  gateway time; `alarm_count` counts distinct activations). On the 19 Nov replay the live run, a recompute and a
  restart's catch-up (it replays from 2 h before its first emitted item) gave identical rows (52 stops, 33 long
  stops, 10 incidents, 96 anomalies). A stacker that goes quiet in a stop gets its incident about 60 s after its last
  point, not 30 s. A late alarm can revise a stop, and its incident, for 27 min of the stacker's data time after the stop
  ended (1,620 s); the incident builder forgets an incident when the stop detector has released all its stops, so live
  and recompute agree on that too. In a replay a gap of more than about 330 s in all stackers' data is counted in full
  by a recompute and as 30 s live, which can change a `data_gap` flag (shorter gaps only change when a decision is made).
  See the Phase 2 report.

### Check a replay

After a full replay (stop `rca-detect` first for the recompute; the counts work any time):

```powershell
docker compose exec -T db psql -U postgres -d blyzk -c "SELECT count(*) AS stops, count(*) FILTER (WHERE NOT short) AS long_stops, count(*) FILTER (WHERE data_gap) AS gaps FROM twin.stops WHERE stacker = 7"
docker compose exec -T db psql -U postgres -d blyzk -c "SELECT count(*), count(*) FILTER (WHERE status = 'open') AS open FROM twin.incidents WHERE stacker = 7"
docker compose exec -T db psql -U postgres -d blyzk -c "SELECT detector, count(*) FROM twin.anomalies GROUP BY 1"
```

Expected for the 19 Nov recording: 51 stops +-2, 32 long stops +-2, at most 32 incidents (design section 8). The last run gave 52, 33 and 10 (96 anomalies), and a recompute gave the same rows.

## Environment variables

All are read by `src/rca/core/settings.py`. Values in the env files are the defaults of the dev profile. Each variable lives in
the file named in the table under "What runs": `MQTT_*` in `infra/env/ingest.env`, `OPCUA_*` in `infra/env/collector.env`,
`REPLAY_BROKER_*` in `infra/env/replay.env`, the rest in `services/rca-service/.env`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `POSTGRES_PASSWORD`, `BLYZK_OWNER_PASSWORD`, `BLYZK_API_PASSWORD` | none | Passwords of the superuser and the two roles (`infra/env/db.env`, compose only). `migrate.env` repeats `BLYZK_OWNER_PASSWORD`, `api.env` repeats `BLYZK_API_PASSWORD`. |
| `MOSQUITTO_USERNAME`, `MOSQUITTO_PASSWORD` | none | Login created in the dev broker (`infra/env/mosquitto.env`, compose only). |
| `RCA_DATABASE_URL` | built | Async SQLAlchemy URL. When unset, `Settings` builds `postgresql+asyncpg://blyzk_api:<BLYZK_API_PASSWORD>@<DB_HOST>:5432/blyzk`. On the host, export it in your shell. |
| `BLYZK_API_PASSWORD`, `DB_HOST` | required unless `RCA_DATABASE_URL` is set; `db` | Password of the `blyzk_api` login (`infra/env/api.env`) and the database host the URL is built with. |
| `MIGRATION_DATABASE_URL` | none | URL of role `blyzk_owner` for Alembic (falls back to `RCA_DATABASE_URL`, which only works on a database you own). Compose builds it in `migrate`. |
| `RCA_SHARED_SECRET` | required | HS256 secret for the stream tokens (`POST /v1/auth/stream-token`, used on the WebSocket) and the run tokens of background runs, at least 32 characters. Only `rca-api` and `rca-jobs` read it. |
| `TWIN_ENABLED` | `true` | `false` makes `rca-api` serve the app domains only: no plant routes, no plant stores, no state tracker, no bus consumer; `/v1/ready` then checks the database alone and reports `"bus": null`. |
| `TWIN_SOURCE_MODE` | `live` in code, `replay` in `.env.example` | `live` or `replay`. |
| `TWIN_OVERVIEW_SCOPE` | `stacking:*` | Stackers shown on the overview. |
| `TWIN_RCA_SCOPE` | `stacking:7` | Stacker with full process values and detail page. |
| `RETENTION_DAYS` | `30` | Days of raw data, stops, incidents and anomalies kept. `rca-detect` applies it every hour on the source clock (replay: the newest replayed event, and nothing is deleted before the first event has been seen). Lives in `.env`; `migrate.env` reads it only to re-create the old retention policies on a downgrade. |
| `FRESHNESS_S` | `300` | Seconds after which a signal counts as stale. |
| `MQTT_HOST` | unset | Source broker host. Unset means no broker. |
| `MQTT_PORT` | `1883` | Source broker port. |
| `MQTT_USERNAME`, `MQTT_PASSWORD` | unset | Source broker login. |
| `MQTT_CLIENT_ID` | `blyzk-twin-ingest` | MQTT client id of the ingest worker. Fixed id and a persistent session: run only **one** ingest instance per broker, a second one with the same id kicks the first off in a loop. |
| `MQTT_TOPICS` | `maa/#` | Comma-separated subscribe filters. |
| `MQTT_TLS_CA`, `MQTT_TLS_CERT`, `MQTT_TLS_KEY` | unset | TLS files for the source broker. Cert and key go together. |
| `BUS_HOST`, `BUS_PORT` | `mosquitto`, `1883` | Internal bus broker (the worker publishes here). |
| `BUS_USERNAME`, `BUS_PASSWORD` | unset | Internal bus login. |
| `REPLAY_BROKER_HOST`, `REPLAY_BROKER_PORT` | `mosquitto`, `1883` | Where replay publishes. Dev broker only. |
| `REPLAY_BROKER_USERNAME`, `REPLAY_BROKER_PASSWORD` | unset | Replay broker login. |
| `MQTT_LIVE_HOST` | unset | Plant broker host. A second check: replay and the bus refuse to publish to it. |
| `TWIN_ALLOW_NONLOCAL_BUS` | unset | Process environment only (not `.env`). `1` lets the bus and replay publish to a non-local host. Leave unset. |
| `OPCUA_ENABLED` | `false` | Turns the collector on. |
| `OPCUA_ENDPOINT` | unset | `opc.tcp://host:port/path`. Required when enabled. |
| `OPCUA_SECURITY_POLICY` | `None` | `None`, `Basic256Sha256`, `Aes128_Sha256_RsaOaep`, ... |
| `OPCUA_SECURITY_MODE` | `None` | `Sign` or `SignAndEncrypt` when a policy is set. |
| `OPCUA_CLIENT_CERT`, `OPCUA_CLIENT_KEY` | unset | Client certificate and key, required for any policy other than `None`. |
| `OPCUA_SERVER_CERT` | unset | Server certificate to pin. |
| `OPCUA_USERNAME`, `OPCUA_PASSWORD` | unset | Read-only OPC UA account. |
| `OPCUA_NODES_FILE` | unset | YAML node map. Required when enabled. |
| `RCA_ALLOWED_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Browser origins allowed on `/v1/stream`. |
| `TEMPLATE_PATH` | `config/stacker.yaml` | Machine-type template. |
| `LOG_LEVEL` | `INFO` | Log level. |
| `REPLAY_SPEED`, `REPLAY_CSV` | `10`, `_Clone__MAA_Query.csv` | Shell or root `.env` variables read by `docker-compose.yml` for the `replay` service. |

## Connect the real broker (Cybus)

1. Ask the broker admin for a **read-only MQTT user**. Its ACL should allow **subscribe only** on the MAA topics (`maa/#`, or the narrower filters you list in `MQTT_TOPICS`) and nothing else: no publish, no other topics. The service never publishes there, so a publish-capable account is a risk for no benefit.
2. Get the broker's CA certificate (and a client certificate and key if the broker needs mutual TLS). Put them in a folder outside git and mount it read-only into `ingest-mqtt`, for example with a `docker-compose.override.yml` next to `docker-compose.yml`:

   ```yaml
   services:
     ingest-mqtt:
       volumes:
         - ./certs:/certs:ro
   ```

3. In `infra/env/ingest.env` (only `ingest-mqtt` reads it) set:

   ```
   MQTT_HOST=<cybus-broker-host>
   MQTT_PORT=8883
   MQTT_USERNAME=<read-only user>
   MQTT_PASSWORD=<its password>
   MQTT_TLS_CA=/certs/ca.pem
   # MQTT_TLS_CERT=/certs/client.pem
   # MQTT_TLS_KEY=/certs/client.key
   ```

   and in `services/rca-service/.env`:

   ```
   TWIN_SOURCE_MODE=live
   MQTT_LIVE_HOST=<cybus-broker-host>
   ```

   `MQTT_LIVE_HOST` must be the same host as `MQTT_HOST`. Replay and the bus only publish to local hosts anyway; this is a second check, so recorded data can never reach the plant broker. `BUS_*` stays on the local Mosquitto.
4. Do not start the `replay` profile in live mode. Restart with `docker compose up -d ingest-mqtt rca-api`.

## Connect OPC UA later

The collector only browses, reads and subscribes. Configure it in `infra/env/collector.env` (only `collector-opcua` reads it). Compose sets `OPCUA_ENABLED`, `OPCUA_ENDPOINT` and `OPCUA_NODES_FILE` for the simulator in `docker-compose.yml`; for a real server override those three under `collector-opcua: environment:` in a `docker-compose.override.yml` and put the rest here:

```
OPCUA_ENABLED=true
OPCUA_ENDPOINT=opc.tcp://<server>:4840/<path>
OPCUA_SECURITY_POLICY=Basic256Sha256
OPCUA_SECURITY_MODE=SignAndEncrypt
OPCUA_CLIENT_CERT=/certs/opcua-client.pem
OPCUA_CLIENT_KEY=/certs/opcua-client.key
OPCUA_SERVER_CERT=/certs/opcua-server.pem
OPCUA_USERNAME=<read-only account>
OPCUA_PASSWORD=<password>
OPCUA_NODES_FILE=config/<your-node-map>.yaml
```

- Policy and mode must be offered by the server. With `OPCUA_SECURITY_POLICY=None` the traffic is not signed or encrypted. Use that only for the simulator.
- Generate a client certificate and have the server admin trust it. `OPCUA_SERVER_CERT` pins the server certificate you were given.
- Use a **read-only account** on the server (no write or method permissions). The code does not call write or method services, but the account should not be able to either.
- The node map (`config/opcua-nodes.sim.yaml` shows the format) lists node ids, asset paths, tags and units. Mount the certificates like in the broker section, onto `collector-opcua`.
- Try it first with the simulator: `docker compose --profile opcua up -d --build opcua-sim collector-opcua`. Port 4840 must be free (stop any other simulator).

## Dev tokens

The REST API takes a **session token** as the bearer (`POST /v1/auth/sign-in`, see "Check it" above). The WebSocket takes a
**stream token** in `?token=`: a 60-second HS256 JWT signed with `RCA_SHARED_SECRET` (claims `sub`, `name`, `role`, `use=stream`,
`iss=blyzk`, `aud=blyzk-stream`) that a signed-in user gets from `POST /v1/auth/stream-token`. It has its own audience, so no REST
route accepts it as a bearer. To try the socket without a browser:

```powershell
docker compose exec -T rca-api python -m rca.core.auth dev-token --role engineer
```

prints one (roles: `admin`, `engineer`, `operator`); from the host, `uv run python -m rca.core.auth dev-token` works the same with
the secret in `.env`. It is good for `/v1/stream?token=<it>` only.

## Database migrations

Alembic is the only migration tool (`alembic/versions/`). From the repository root: `npm run db:migrate`
(`docker compose run --rm migrate`). The migrations are baked into the image, so after you add or change one rebuild it first: `docker compose run --rm --build migrate`. Or on the host, with the owner login in your shell:
`$env:MIGRATION_DATABASE_URL = "postgresql+asyncpg://blyzk_owner:<password>@127.0.0.1:5432/blyzk"; uv run alembic upgrade heads`.

There are two independent branches, so `upgrade head` (singular) refuses to run. Use `heads` for both, `app@head` for the app
tables only (plain Postgres, no TimescaleDB: for example a hosted database) or `twin@head` for the plant tables only.
`uv run alembic current` should list both revisions on the local stack. A new migration extends one branch:
`uv run alembic revision --head app@head -m "what changed"` (or `twin@head`). Write the SQL by hand with `op.execute`,
in schema `twin` for plant tables (branch `twin`) and `public` for app tables (branch `app`). New tables get the right grants for `blyzk_api`
through the default privileges set in `infra/db/grants.sql`; after every upgrade `alembic/env.py` takes `alembic_version` away from it again.

The app tables are also defined as SQLAlchemy Core tables in `src/rca/db/app_tables.py`, which the API code queries. They are not generated from the migrations or the other way round; `tests/integration/test_app_schema.py` checks them against the migrated database. Alembic's `compare_metadata` covers tables, columns, types, server defaults, foreign keys and indexes by name, columns and uniqueness. It does **not** look at CHECK constraints or at the `WHERE` predicate of a partial index, so two more tests do: one compares the CHECK value lists with the tuples, one compares the predicates of the two partial unique indexes on `agent_tasks`. Change the migration and `app_tables.py` together. The text enums (`WIDGET_STATUSES` ...) live in `app_tables.py` only.

## Development

From `services/rca-service` (GNU make; on Windows run the commands shown):

| Target | Command |
| --- | --- |
| `make up` / `make down` | `docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt rca-detect` / `docker compose --profile replay --profile opcua down` |
| `make test` | `uv run pytest tests/unit -q` |
| `make test-int` | `uv run pytest -m integration -q` |
| `make replay-prepare` | `uv run python -m rca.connectors.replay prepare ...` |
| `make replay [SPEED=10]` | `up`, prepare if needed, then the replay container |
| `make openapi` | `uv run python -m rca.api.export_openapi` (writes `openapi.json`) |

Integration tests need Docker services and these variables (skipped when unset):

| Variable | Points at |
| --- | --- |
| `RCA_TEST_DATABASE_URL` | A **superuser** URL of a TimescaleDB server, for example `postgresql://postgres:dev@127.0.0.1:5433/postgres` (`docker run -d --name twin-db-test -p 127.0.0.1:5433:5432 -e POSTGRES_PASSWORD=dev timescale/timescaledb-ha:pg17`). The tests drop and re-create a database `blyzk_test` there, with the same roles as production (`infra/db/roles.sql`, `grants.sql`), and migrate it to head. |
| `RCA_TEST_BUS_HOST`, `RCA_TEST_BUS_PORT` | A Mosquitto broker **without** auth: `docker run -d --name twin-mqtt-test -p 127.0.0.1:1884:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf` |
| `RCA_TEST_OPCUA_ENDPOINT` | The simulator, for example `opc.tcp://127.0.0.1:4840/freeopcua/server/` |

`uv run pytest -q` runs the 847 unit tests (4 skipped). With all three set, `uv run pytest -m integration -q` runs 108; without the simulator it runs 104 and skips 1. The test builders are in `tests/fixtures/builders.py`. Store, API and detection tests use **one fixed epoch** (`T0`, 2026-11-19 12:00 UTC), the date of the replay, not the wall clock. The retention job compares data with its source clock, so a test that starts a retention run with a wall-clock "now" on that data deletes it: pass the clock explicitly (the existing retention tests do).

### Running the Python processes natively on Windows

The compose stack (Linux containers) is the supported way to run rca. If you start a worker or the replay tool directly on a Windows host, they use asyncio's selector event loop (aiomqtt needs it). CPython's selector socket transport has no `sendmsg` there and, in the versions checked (3.13 and 3.14), silently drops a buffer when the socket is full (`_write_send` removes it from its queue before `send()` succeeds; fixed in 3.15). A large database write (asyncpg `executemany`) could lose whole rows without an error. `rca.workers.runtime.use_windows_selector_loop()` therefore replaces that one method, but only when its source is the one that was checked (CPython 3.13.1 and 3.14.6); on any other version it logs `selector_send_fix_skipped` and leaves the loop alone, so check the log after upgrading Python. The tests use the same function (`tests/conftest.py`).

## Troubleshooting

- **`error during connect` / `The system cannot find the file specified` from docker**: Docker Desktop is not running. Start it and wait until it says "running".
- **`port is already allocated` / `address already in use`** on 5432, 1883, 8080 or 4840: another container or program uses it. Find it with `netstat -ano | findstr :5432` or `docker ps`, stop it, then retry. Other containers (for example test databases on 5433/1884) do not conflict.
- **`env file ... .env not found`**: copy the `*.example` files (`infra/env/*.env.example`, `services/rca-service/.env.example`) first; `scripts\dev-replay.ps1` does it.
- **`rca-api` exits with `RCA_SHARED_SECRET ... at least 32 characters`**: the placeholder is still there. Generate a real secret.
- **`password authentication failed for user "blyzk_api"` (or `blyzk_owner`)**: the volume was created with another password, or the password differs between `db.env` and `api.env` / `migrate.env`. See the note under "What runs". On a volume from before `blyzk_api` the role does not exist yet: follow "Adopt the new login on an existing volume".
- **`/v1/assets` shows everything `unconfirmed`**: the replay has not reached those stackers yet, or no PackML message arrived within 300 s of source time. Wait, or raise `REPLAY_SPEED`. Check `docker compose logs ingest-mqtt` for the `ingest_stats` lines (`received`, `skipped`, `written`).
- **Incidents stay empty or stop growing**: check `docker logs --tail 50 ai-agentic-dashboard-rca-detect-1`. `detect_started` is logged first, then `detect_caught_up`, then `detect_stats` every 60 s (`received`, `fed`, `duplicates`, `skipped`, `written`, `write_dropped`). A `detect_task_died` line means the worker exited and Docker restarts it. A `detect_bus_not_connected` line means the bus never connected: the 5-s tick (and with it every time-driven decision) stays paused until it does, so check `BUS_*` and the broker.
- **An incident page says the timeline was cut**: the window holds more than 5,000 alarms (ignored and info ones count) or 1,000 anomalies; the newest are left out. Rebuild `rca-api` if the flag is missing from a response (`truncated` in `/v1/incidents/<id>`).
- **Dismiss answers 403 behind a reverse proxy**: the browser's `Origin` differs from the origin Next.js sees. Make the proxy send `X-Forwarded-Proto` and `X-Forwarded-Host`.
- **`scripts\dev-replay.ps1` stops with `NativeCommandError` right after "Image ... Building"**: you redirected its output with `2>&1` in Windows PowerShell 5, which turns docker's progress lines (stderr) into errors. Run the script without a redirect.
- **`docker compose logs` seems to hang** on Windows PowerShell: use `docker logs --tail 50 <container>` instead.
- **Replay: `refusing to replay`**: `TWIN_SOURCE_MODE` is not `replay`, or `REPLAY_BROKER_HOST` is not a local broker (or equals `MQTT_LIVE_HOST`).
- **Replay: `prepare` fails or takes very long**: it reads the whole 5 GB CSV. It needs about 4 GB of free memory and disk space for temporary files next to the Parquet file.
- **Files in `data/` not writable on Linux**: the container user has uid 1000. `chmod -R a+rwX services/rca-service/data` or run as that uid.
