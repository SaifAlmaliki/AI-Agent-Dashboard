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

```powershell
cd services/rca-service
cp .env.example .env        # Windows: Copy-Item .env.example .env
```

Edit `.env` and replace every `REPLACE_ME`:

| What | Where |
| --- | --- |
| `RCA_SHARED_SECRET` (at least 32 characters) | also in the Next.js `.env` as `RCA_SHARED_SECRET` |
| `POSTGRES_PASSWORD`, `TWIN_DB_PASSWORD`, `BLYZK_DB_PASSWORD` | database roles, see below |
| `MOSQUITTO_PASSWORD` | the same value in `MQTT_PASSWORD`, `BUS_PASSWORD`, `REPLAY_BROKER_PASSWORD` |

Generate a value with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Use URL-safe characters for the
database passwords, because the service puts `TWIN_DB_PASSWORD` into a database URL. The placeholder `REPLACE_ME` is
shorter than 32 characters on purpose: an unedited `RCA_SHARED_SECRET` makes the service refuse to start.

`.env` is git-ignored. Never commit it.

Then, from the repository root:

```powershell
scripts\dev-replay.ps1            # Windows: starts the stack and the CSV replay
```

or on Linux/macOS from `services/rca-service`: `make replay`. Both run the same steps:

1. `docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt`
2. `docker compose --profile replay up -d --build replay`

Check it:

```powershell
curl.exe http://127.0.0.1:8080/v1/health            # {"status":"ok"}
curl.exe http://127.0.0.1:8080/v1/ready             # {"db":true,"bus":true}
$token = docker compose exec -T rca-api python -m rca.core.auth dev-token
curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8080/v1/assets
```

The Next.js app runs on the host (`npm run dev`) and reads `RCA_API_URL`, `RCA_WS_PUBLIC_URL` and `RCA_SHARED_SECRET` from its own `.env`.

## What runs

| Service | Profile | Purpose |
| --- | --- | --- |
| `db` | | `timescale/timescaledb-ha:pg17`, `127.0.0.1:5432`, volume `twin-db`. First start creates roles `twin_app` and `blyzk_app`, databases `twin` and `blyzk` (each owned by its role, `CONNECT` revoked from `PUBLIC`) and the extensions `timescaledb` and `vector` in `twin`. |
| `mosquitto` | | Dev broker, `127.0.0.1:1883`, no anonymous access. The password file is generated at start from `MOSQUITTO_USERNAME` / `MOSQUITTO_PASSWORD`. |
| `migrate` | | One-shot `alembic upgrade head`. |
| `rca-api` | | FastAPI on `127.0.0.1:8080`. |
| `ingest-mqtt` | | Subscribes to the source broker (read-only), writes time series, publishes events on the internal bus. |
| `replay` | `replay` | Plays the CSV export into the dev broker. |
| `opcua-sim`, `collector-opcua` | `opcua` | IndustriAgents mock plant on `127.0.0.1:4840` and the read-only collector pointed at it. |

Passwords are read from `.env` through `env_file`, never from the compose file. The services build their database URL
from `TWIN_DB_PASSWORD` at start-up (`rca-api`, `migrate`, `ingest-mqtt`), so the value of `RCA_DATABASE_URL` in `.env`
only matters for commands you run on the host (`uv run alembic ...`, pytest). The database init script
(`infra/db/10-init.sh`) runs only on an empty volume. After changing a database password, either `ALTER ROLE` by hand
or recreate the volume with `docker compose down -v` (this deletes the stored data).

## Replay

`TWIN_SOURCE_MODE=replay` (the default in `.env.example`) makes the service treat the dev broker as the source.
Every event is tagged with its source, and `/v1/meta` reports `source_mode`.

- The first `replay` run filters the stacking rows of the CSV and writes `data/replay/stacking.parquet` (takes minutes, needs the CSV). Later runs reuse it.
- Playback speed: `REPLAY_SPEED` (default `10`) from the shell or the root `.env`, for example `$env:REPLAY_SPEED=30; docker compose --profile replay up -d replay` or `make replay SPEED=30`. The pause between two messages is capped at 5 s.
- Another CSV file name: `REPLAY_CSV` (default `_Clone__MAA_Query.csv`, looked up in `nov 19 all signals/`).
- "Now" in replay mode is the latest ingested event time, so the UI shows the 2026-11-19 data as current.
- Replay refuses to publish when `REPLAY_BROKER_HOST` equals `MQTT_LIVE_HOST`, or when `TWIN_SOURCE_MODE` is not `replay`.
- Stop it with `docker compose --profile replay stop replay`. To replay from the start, wipe the stored data with `docker compose down -v` and run the script again.

Run the steps by hand with uv (stack must be up): `uv run python -m rca.connectors.replay prepare --csv <csv> --out data/replay/stacking.parquet`, then `... play --file data/replay/stacking.parquet --speed 10`. The host reaches the broker on `127.0.0.1:1883`, so set `REPLAY_BROKER_HOST=127.0.0.1` for that.

## Environment variables

All are read by `src/rca/core/settings.py`. Values in `.env` are the defaults of the dev profile.

| Variable | Default | Meaning |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | none | Superuser password of the `db` container (compose only). |
| `TWIN_DB_PASSWORD` | none | Password of role `twin_app` (compose only). |
| `BLYZK_DB_PASSWORD` | none | Password of role `blyzk_app` (compose only). |
| `MOSQUITTO_USERNAME`, `MOSQUITTO_PASSWORD` | none | Login created in the dev broker (compose only). |
| `RCA_DATABASE_URL` | required | Async SQLAlchemy URL of the twin database. Compose overrides it with the in-network URL. |
| `RCA_SHARED_SECRET` | required | HS256 secret shared with Next.js, at least 32 characters. |
| `TWIN_SOURCE_MODE` | `live` in code, `replay` in `.env.example` | `live` or `replay`. |
| `TWIN_OVERVIEW_SCOPE` | `stacking:*` | Stackers shown on the overview. |
| `TWIN_RCA_SCOPE` | `stacking:7` | Stacker with full process values and detail page. |
| `RETENTION_DAYS` | `14` | Days of time series kept. Applied when the migration runs. |
| `FRESHNESS_S` | `300` | Seconds after which a signal counts as stale. |
| `MQTT_HOST` | unset | Source broker host. Unset means no broker. |
| `MQTT_PORT` | `1883` | Source broker port. |
| `MQTT_USERNAME`, `MQTT_PASSWORD` | unset | Source broker login. |
| `MQTT_CLIENT_ID` | `blyzk-twin-ingest` | MQTT client id of the ingest worker. |
| `MQTT_TOPICS` | `maa/#` | Comma-separated subscribe filters. |
| `MQTT_TLS_CA`, `MQTT_TLS_CERT`, `MQTT_TLS_KEY` | unset | TLS files for the source broker. Cert and key go together. |
| `BUS_HOST`, `BUS_PORT` | `mosquitto`, `1883` | Internal bus broker (the worker publishes here). |
| `BUS_USERNAME`, `BUS_PASSWORD` | unset | Internal bus login. |
| `REPLAY_BROKER_HOST`, `REPLAY_BROKER_PORT` | `mosquitto`, `1883` | Where replay publishes. Dev broker only. |
| `REPLAY_BROKER_USERNAME`, `REPLAY_BROKER_PASSWORD` | unset | Replay broker login. |
| `MQTT_LIVE_HOST` | unset | Plant broker host. Replay refuses to publish to it. |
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

3. In `.env` set:

   ```
   TWIN_SOURCE_MODE=live
   MQTT_HOST=<cybus-broker-host>
   MQTT_PORT=8883
   MQTT_USERNAME=<read-only user>
   MQTT_PASSWORD=<its password>
   MQTT_TLS_CA=/certs/ca.pem
   # MQTT_TLS_CERT=/certs/client.pem
   # MQTT_TLS_KEY=/certs/client.key
   MQTT_LIVE_HOST=<cybus-broker-host>
   ```

   `MQTT_LIVE_HOST` must be the same host as `MQTT_HOST`. It makes the replay refuse to publish there, so recorded data can never reach the plant broker. `BUS_*` stays on the local Mosquitto.
4. Do not start the `replay` profile in live mode. Restart with `docker compose up -d ingest-mqtt rca-api`.

## Connect OPC UA later

The collector only browses, reads and subscribes. Configure it in `.env`:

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

The API wants an HS256 JWT signed with `RCA_SHARED_SECRET` (claims `sub`, `name`, `role`, `iat`, `exp`, `iss=blyzk`, `aud=rca-api`). The Next.js app creates them. For curl and tests:

```powershell
docker compose exec -T rca-api python -m rca.core.auth dev-token --role engineer
```

The token lives 60 seconds. Roles: `admin`, `engineer`, `operator`, `member`. From the host, `uv run python -m rca.core.auth dev-token` works the same with the secret in `.env`.

## Development

From `services/rca-service` (GNU make; on Windows run the commands shown):

| Target | Command |
| --- | --- |
| `make up` / `make down` | `docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt` / `docker compose --profile replay --profile opcua down` |
| `make test` | `uv run pytest tests/unit -q` |
| `make test-int` | `uv run pytest -m integration -q` |
| `make replay-prepare` | `uv run python -m rca.connectors.replay prepare ...` |
| `make replay [SPEED=10]` | `up`, prepare if needed, then the replay container |
| `make openapi` | `uv run python -m rca.api.export_openapi` (writes `openapi.json`) |

Integration tests need Docker services and these variables (skipped when unset):

| Variable | Points at |
| --- | --- |
| `RCA_TEST_DATABASE_URL` | A TimescaleDB database, for example `postgresql+asyncpg://user:pw@127.0.0.1:5433/postgres` |
| `RCA_TEST_BUS_HOST`, `RCA_TEST_BUS_PORT` | A Mosquitto broker **without** auth: `docker run -d --name twin-mqtt-test -p 127.0.0.1:1884:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf` |
| `RCA_TEST_OPCUA_ENDPOINT` | The simulator, for example `opc.tcp://127.0.0.1:4840/freeopcua/server/` |

## Troubleshooting

- **`error during connect` / `The system cannot find the file specified` from docker**: Docker Desktop is not running. Start it and wait until it says "running".
- **`port is already allocated` / `address already in use`** on 5432, 1883, 8080 or 4840: another container or program uses it. Find it with `netstat -ano | findstr :5432` or `docker ps`, stop it, then retry. Other containers (for example test databases on 5433/1884) do not conflict.
- **`env file ... services/rca-service/.env not found`**: copy `.env.example` to `.env` first.
- **`rca-api` exits with `RCA_SHARED_SECRET ... at least 32 characters`**: the placeholder is still there. Generate a real secret.
- **`password authentication failed for user "twin_app"`**: the volume was created with an older password. See the note under "What runs".
- **`/v1/assets` shows everything `unconfirmed`**: the replay has not reached those stackers yet, or no PackML message arrived within 300 s of source time. Wait, or raise `REPLAY_SPEED`. Check `docker compose logs ingest-mqtt` for the `ingest_stats` lines (`received`, `skipped`, `written`).
- **`docker compose logs` seems to hang** on Windows PowerShell: use `docker logs --tail 50 <container>` instead.
- **Replay: `refusing to replay`**: `TWIN_SOURCE_MODE` is not `replay`, or `REPLAY_BROKER_HOST` equals `MQTT_LIVE_HOST`.
- **Replay: `prepare` fails or takes very long**: it reads the whole 5 GB CSV. It needs about 4 GB of free memory and disk space for temporary files next to the Parquet file.
- **Files in `data/` not writable on Linux**: the container user has uid 1000. `chmod -R a+rwX services/rca-service/data` or run as that uid.
