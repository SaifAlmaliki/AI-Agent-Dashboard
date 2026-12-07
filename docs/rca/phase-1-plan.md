# RCA Phase 1 — Ingest, live stream, overview and trends — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stacker data flows read-only from MQTT (Cybus, or the 19 Nov CSV replayed into a local broker) into Timescale and a live WebSocket, and blyzk shows the Stacking-area overview (all 32 stackers, only 7 clickable), a stacker-7 station page and live trends.

**Architecture:** One `uv` project in `services/rca-service` with shared Pydantic models and three entrypoints run as separate containers: `ingest-mqtt` (MQTT → parse → Timescale + internal bus), `collector-opcua` (built, off by default) and `rca-api` (FastAPI REST + WebSocket; subscribes to the internal bus for state and fan-out). Next.js reaches rca-api only through its own route handlers (signed 60 s JWT); the browser opens the WebSocket with a short-lived token from `/api/rca/stream-token`.

**Tech Stack:** Python 3.11+ (dev 3.13), uv 0.12, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, SQLAlchemy 2 async + asyncpg, Alembic, aiomqtt, asyncua `>=2.1,<2.2`, DuckDB + PyArrow, PyJWT, structlog, PyYAML, pytest + pytest-asyncio + httpx. Next.js 16.2, React 19.2, recharts 3, shadcn base-nova, `openapi-typescript` 7.13 (dev). TimescaleDB-HA pg17, Eclipse Mosquitto 2.

**Spec:** `docs/rca/PLAN.md` (approved 2026-12-07). Data notes: `nov 19 all signals/2026-11-19-shopfloor-signals.md`.

## Global Constraints

- **No write path to the plant.** No OPC UA `write_value`/`write_values`/`call_method` and no MQTT publish to the source broker anywhere under `services/rca-service/src/`. The internal bus and replay publish only to the local dev broker.
- No secrets in git. Every new variable goes into `services/rca-service/.env.example` and the root `.env.example`.
- All Compose ports bind to `127.0.0.1`.
- `*.csv` stays git-ignored. Test fixtures are hand-made JSONL in `services/rca-service/tests/fixtures/` (shapes copied from the data notes, values invented).
- Timestamps: UTC everywhere. `gateway_ts_berlin` is never read.
- Point time = `orig_ts` when `|orig_ts − gateway_ts| ≤ 300 000 ms`, else `gateway_ts` with `quality="uncertain"` and `clock_skew=True`.
- Freshness window 300 s. Retention `RETENTION_DAYS=14`.
- PackML (ISA-TR88): running = 6; stopped = 2, 7, 8, 9, 10, 11; suspended = 1, 3, 4, 5, 12, 13, 14, 15 or mode 2/3; unconfirmed = stale or no PackML seen. Fallback without PackML: both cut counters unchanged > 60 s → stopped; last type-34 `mode` not `automatic` → suspended.
- Overview: stackers 1–32 (`TWIN_OVERVIEW_SCOPE=stacking:*`); full process values and the detail page only for `TWIN_RCA_SCOPE=stacking:7`.
- "Now" in every "last N hours" query is the **source clock**: wall clock in `live` mode, latest ingested event time in `replay` mode.
- JWT: HS256, secret `RCA_SHARED_SECRET` (≥ 32 bytes), claims `sub`, `name`, `role`, `iat`, `exp` (+60 s), `iss="blyzk"`, `aud="rca-api"`, leeway 5 s.
- Next.js: Server Components by default; shadcn components from `components/ui`; theme tokens, no inline colours; `RouteContext`-style `params: Promise<…>`; no `NEXT_PUBLIC_` for rca URLs (frozen at build).
- UI copy in English, kept in `lib/rca/copy.ts`.
- Commit after every task. The Next.js app must pass `npm run build` and `npm test` after every Next.js task.

## Review Focus

1. **Garbage on the bus** (non-JSON, missing `meta`, MES answers, unknown payload types, huge bodies > 1 MB) → skipped and counted per reason, worker keeps running. Test in Task 3 (`test_parse_rejects`) and Task 7 (`test_worker_survives_bad_payloads`).
2. **Broker or DB outage mid-stream** → MQTT reconnects with backoff (1 s → 30 s); a failed batch write is retried 3×, then dropped with a counted error, never blocking the subscription. Test in Task 7 (`test_worker_retries_then_drops_batch`).
3. **Slow or expired WebSocket clients** → per-client queue of 1 000 messages, drop-oldest with a `{"type":"lagged"}` notice; bad/expired token closes with 1008; the hook reconnects with a fresh token. Tests in Task 6 (`test_hub_drops_oldest_for_slow_client`) and Task 10 (`test_stream_rejects_bad_token`).
4. **Old and new tag names together** (`deprecated_x` and `x` in one message or within the same ms) → one canonical point. Test in Task 3 (`test_deprecated_alias_dedup`).
5. **Replay mistaken for live** → every event carries `source`, `/v1/meta` reports `source_mode`, the UI badge reads it, and replay refuses to publish when its broker host equals `MQTT_HOST` of the live source config. Tests in Task 8 (`test_replay_refuses_live_broker`) and Task 10 (`test_meta_reports_source_mode`).

---

## File Structure

```
services/rca-service/
  pyproject.toml  uv.lock  Dockerfile  Makefile  README.md  .env.example  alembic.ini
  config/stacker.yaml                     stacker type template (aliases, stations, PackML map, scopes)
  config/opcua-nodes.sim.yaml             node map for the IndustriAgents simulator
  alembic/env.py  alembic/versions/0001_timeseries.py
  src/rca/
    __init__.py
    core/settings.py   core/logging.py   core/models.py   core/template.py   core/clock.py   core/auth.py   core/db.py
    connectors/maa.py  connectors/mqtt.py  connectors/replay.py  connectors/opcua.py
    ingest/store.py    ingest/timescale.py  ingest/memory.py  ingest/bus.py  ingest/hub.py
    detect/state.py
    api/app.py  api/deps.py  api/export_openapi.py  api/schemas.py
    api/routers/health.py  meta.py  assets.py  tags.py  series.py  alarms.py  stream.py
    workers/ingest_mqtt.py  workers/collector_opcua.py  workers/bus_consumer.py
  tests/conftest.py
  tests/fixtures/maa_stacker7.jsonl  tests/fixtures/jwt_vector.json  tests/fixtures/mini_bronze.py
  tests/unit/…  tests/integration/…  (integration tests marked `integration`, need Docker)
  openapi.json                            exported contract, committed
infra/db/init.sql  infra/mosquitto/mosquitto.conf  infra/opcua-sim/Dockerfile
docker-compose.yml  THIRD_PARTY_NOTICES.md  scripts/dev-replay.ps1
lib/rca/api-types.ts (generated)  lib/rca/token.ts (+test)  lib/rca/client.ts  lib/rca/status.ts (+test)  lib/rca/copy.ts
app/api/rca/[...path]/route.ts  app/api/rca/stream-token/route.ts
hooks/use-rca-stream.ts
components/plant/stacker-grid.tsx  alarms-per-stacker.tsx  top-alarms.tsx  source-badge.tsx  readonly-badge.tsx  trend-chart.tsx  tag-picker.tsx  station-list.tsx  plant-unavailable.tsx
app/dashboard/(workspace)/plant/page.tsx  plant/stackers/[stacker]/page.tsx  plant/trends/page.tsx
Modify: app/globals.css, components/dashboard/app-sidebar.tsx, components/dashboard/dashboard-header.tsx, package.json, .env.example, CLAUDE.md, README.md
```

Python commands run from `services/rca-service`. Unit tests: `uv run pytest tests/unit -q`. Integration tests: `docker compose up -d db mosquitto opcua-sim` then `uv run pytest -m integration -q`.

---

### Task 1: rca-service scaffold, settings, logging, health

**Files:**
- Create: `services/rca-service/pyproject.toml`, `src/rca/__init__.py`, `src/rca/core/settings.py`, `src/rca/core/logging.py`, `src/rca/api/app.py`, `src/rca/api/routers/health.py`, `Dockerfile`, `.env.example`, `tests/conftest.py`, `tests/unit/test_settings.py`, `tests/unit/test_health.py`
- Modify: `.gitignore` (add `services/rca-service/.venv/`, `**/__pycache__/`, `services/rca-service/data/`)

**Interfaces:**
- Produces: `Settings` (pydantic-settings, `env_file=".env"`), `get_settings() -> Settings` (lru-cached), `create_app(settings: Settings | None = None) -> FastAPI`, `configure_logging(level: str) -> None` (structlog JSON to stdout).
- `Settings` fields (env names verbatim): `RCA_DATABASE_URL: str`, `RCA_SHARED_SECRET: SecretStr` (min 32 chars), `TWIN_SOURCE_MODE: Literal["live","replay"]="live"`, `TWIN_OVERVIEW_SCOPE="stacking:*"`, `TWIN_RCA_SCOPE="stacking:7"`, `RETENTION_DAYS=14`, `FRESHNESS_S=300`, `MQTT_HOST`, `MQTT_PORT=1883`, `MQTT_USERNAME|None`, `MQTT_PASSWORD: SecretStr|None`, `MQTT_CLIENT_ID="blyzk-twin-ingest"`, `MQTT_TOPICS="maa/#"` (comma list), `MQTT_TLS_CA|None`, `MQTT_TLS_CERT|None`, `MQTT_TLS_KEY|None`, `BUS_HOST="mosquitto"`, `BUS_PORT=1883`, `BUS_USERNAME|None`, `BUS_PASSWORD|None`, `OPCUA_ENABLED=False`, `OPCUA_ENDPOINT|None`, `OPCUA_SECURITY_POLICY="None"`, `OPCUA_SECURITY_MODE="None"`, `OPCUA_CLIENT_CERT|None`, `OPCUA_CLIENT_KEY|None`, `OPCUA_SERVER_CERT|None`, `OPCUA_USERNAME|None`, `OPCUA_PASSWORD|None`, `OPCUA_NODES_FILE|None`, `TEMPLATE_PATH="config/stacker.yaml"`, `LOG_LEVEL="INFO"`.
- Routes: `GET /v1/health -> {"status":"ok"}`.

- [ ] **Step 1: Write `pyproject.toml`** — `requires-python = ">=3.11"`, package `rca` under `src/`, runtime deps from Tech Stack, dev group `pytest`, `pytest-asyncio`, `httpx`, `ruff`. `[tool.pytest.ini_options]`: `asyncio_mode="auto"`, `markers=["integration: needs docker compose services"]`, `addopts="-m 'not integration'"`. Run `uv sync` → creates `uv.lock`.
- [ ] **Step 2: Write failing tests**

```python
# tests/unit/test_settings.py
def test_settings_reads_env(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    s = Settings()
    assert s.TWIN_RCA_SCOPE == "stacking:7" and s.RETENTION_DAYS == 14 and s.OPCUA_ENABLED is False

def test_settings_rejects_short_secret(monkeypatch):
    monkeypatch.setenv("RCA_SHARED_SECRET", "short")
    with pytest.raises(ValidationError): Settings()

# tests/unit/test_health.py
async def test_health(client):  # conftest: httpx.AsyncClient(transport=ASGITransport(create_app(test_settings)))
    r = await client.get("/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
```

- [ ] **Step 3: Run** `uv run pytest tests/unit -q` → FAIL (import errors).
- [ ] **Step 4: Implement** settings, logging, `create_app` (title "blyzk knowledge twin", version from package), health router.
- [ ] **Step 5: Run** → PASS. `uv run ruff check src tests` → clean.
- [ ] **Step 6: Dockerfile** — `python:3.13-slim`, install uv, `uv sync --frozen --no-dev`, non-root user `twin`, `CMD` overridden per service in Compose. `docker build services/rca-service` succeeds.
- [ ] **Step 7: Commit** `feat(rca): scaffold rca-service with settings and health`

### Task 2: Models, stacker template, source clock

**Files:**
- Create: `src/rca/core/models.py`, `src/rca/core/template.py`, `src/rca/core/clock.py`, `config/stacker.yaml`, `tests/unit/test_models.py`, `tests/unit/test_template.py`, `tests/unit/test_clock.py`

**Interfaces:**
- Produces (Pydantic v2, `model_config = ConfigDict(frozen=True)`):
  - `Quality = Literal["good","uncertain","bad"]`, `Source = Literal["mqtt","opcua","replay"]`
  - `TagPoint(asset_path: str, tag: str, value: float | str | bool, unit: str | None, quality: Quality, timestamp: datetime, gateway_ts: datetime, source: Source, raw_key: str, clock_skew: bool = False)`
  - `AlarmEvent(asset_path: str, stacker: int, station: str, alert_number: int, alert_type: Literal["alarm","warning","info"], text: str, state: Literal["active","reset"], timestamp: datetime, event_id: str, source: Source)`
  - `ModeEvent(asset_path: str, stacker: int, mode: str, state: Literal["activated","deactivated"], timestamp: datetime, source: Source)`
  - `StackerStatus = Literal["running","stopped","suspended","unconfirmed"]`
  - `StackerState(stacker: int, status: StackerStatus, since: datetime | None, packml_state: int | None, packml_mode: int | None, active_alarms: int, top_alarm: str | None, last_seen: datetime | None)`
  - `BusEvent = Annotated[TagBatch | AlarmEvent | ModeEvent, Field(discriminator="kind")]` where every event model has `kind: Literal["tags"|"alarm"|"mode"]` and `TagBatch(kind="tags", items: list[TagPoint])`.
  - `StackerTemplate` loaded by `load_template(path: Path) -> StackerTemplate` with: `area_code="OP100"`, `area_name="Stacking area"`, `site="de.sz"`, `stacker_count=32`, `aliases: dict[str,str]`, `alias_prefixes=["deprecated_"]`, `stations: list[StationRule(code, name, tag_pattern, alarm_pattern)]`, `packml: PackmlMap(state_tag="machine_packml_state", mode_tag="machine_packml_mode", running, stopped, suspended, suspended_modes)`, `counter_tags=["anode_cut_count","cathode_cut_count"]`, `counter_stall_s=60`, `units: dict[str,str]` (empty initially).
  - `StackerTemplate.station_for_tag(tag: str) -> str` and `.station_for_alarm(text: str) -> str` (first match, default `"M"`); `.canonical_tag(raw_key: str) -> str`.
  - `Scope.parse("stacking:7") -> Scope`, `Scope.matches(stacker: int) -> bool` (`stacking:*` matches all; `stacking:1,13` a list).
  - `SourceClock(mode)`: `.observe(ts: datetime) -> None`, `.now() -> datetime` (wall clock in live; max observed in replay; wall clock until first observation).
- `config/stacker.yaml` stations (initial, on the engineer review list): `A` Anode feed `^anode_` / `GVL_A\.`; `K` Cathode feed `^cathode_` / `GVL_K\.`; `C` C stacking `^c_stacking_` / `(?i)GVL_C\.|/C[ _-]?stacking`; `D` and `E` likewise (stacker 7 writes `Alarm/E-stacking_…`, `Alarm/C stacking_…`, stacker 13 writes `W/D stacking_…GVL_D.…`); `G` Robot `^robot_` / `GVL_G\.`; `M` Machine (default: `machine_*`, `*_production_rate`, belts).

- [ ] **Step 1: Write failing tests**

```python
def test_canonical_tag_strips_deprecated(tpl): assert tpl.canonical_tag("deprecated_e_stacking_separator_tension") == "e_stacking_separator_tension"
def test_station_for_tag(tpl):
    assert tpl.station_for_tag("e_stacking_separator_tension") == "E"
    assert tpl.station_for_tag("anode_unwinding_tension") == "A"
    assert tpl.station_for_tag("machine_packml_state") == "M"
def test_station_for_alarm(tpl):
    assert tpl.station_for_alarm("W/D stacking_Tape cutter usage count approaching upper limitGVL_D.Information061") == "D"
    assert tpl.station_for_alarm("A/Robot system failure/GVL_G.Alm_Motor000") == "G"
    assert tpl.station_for_alarm("Alarm/E-stacking_No.1 separator unwinding correction motor limit alarm") == "E"
    assert tpl.station_for_alarm("Alarm/C stacking_camera not on / DE: Stacking - Kamera nicht on") == "C"
    assert tpl.station_for_alarm("A/The negative belt 4 has exceeded the deviation correction range") == "M"
def test_scope():
    assert Scope.parse("stacking:*").matches(27) and Scope.parse("stacking:7").matches(7) and not Scope.parse("stacking:7").matches(12)
def test_bus_event_roundtrip():
    e = AlarmEvent(...); assert TypeAdapter(BusEvent).validate_json(e.model_dump_json()) == e
def test_replay_clock_follows_events():
    c = SourceClock("replay"); c.observe(dt("2026-11-19T12:00:00Z")); c.observe(dt("2026-11-19T11:00:00Z"))
    assert c.now() == dt("2026-11-19T12:00:00Z")
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(rca): event models, stacker template and source clock`

### Task 3: MAA envelope parser

**Files:**
- Create: `src/rca/connectors/maa.py`, `tests/fixtures/maa_stacker7.jsonl`, `tests/unit/test_maa.py`

**Interfaces:**
- Consumes: Task 2 models, `StackerTemplate`, `Scope`.
- Produces:
  - `parse_equipment(source_id: str) -> Equipment | None` — `"de.sz.cp:1.stacking:7.continuous-data"` → `Equipment(site="de.sz", area="cp", machine_type="stacking", number=7, unit="continuous-data")`; non-stacking or unparsable → `None`.
  - `MaaParser(template, overview_scope: Scope, rca_scope: Scope, source: Source)` with `.parse(payload: bytes) -> ParseResult(events: list[BusEvent], skipped: str | None)` and `.stats -> Counter[str]` of skip reasons: `"not_json"`, `"too_large"` (> 1 048 576 bytes), `"no_meta"`, `"mes_answer"` (`interface_class_id != 0`), `"not_stacking"`, `"out_of_scope"`, `"unsupported_type"` (anything but 33, 34, 46), `"bad_body"`.
  - Asset path: `f"{site}/{area}/stacking/{number}/{station}"`, e.g. `de.sz/cp/stacking/7/E`.
  - Type 46 bodies `data: {raw_key: [{value, name?, orig_ts}]}` → one `TagBatch`; only for stackers in `rca_scope`, **except** the PackML tags and the counter tags, which are kept for every stacker in `overview_scope` (the overview needs them).
  - Type 33 → `AlarmEvent` for `overview_scope` (alarm_type from `alert_type`, time from `alert_timestamp` if parsable else `gateway_ts`).
  - Type 34 → `ModeEvent` (`mode_state` `mode_activated` → `"activated"`).
  - Dedup inside one message: same `(canonical tag, timestamp)` keeps one point, preferring the non-deprecated key.

- [ ] **Step 1: Write the fixture** — 12 JSONL lines covering: a type-46 stacker-7 message with `deprecated_e_stacking_separator_tension` **and** `e_stacking_separator_tension` at the same `orig_ts`; a type-46 with a point lacking `name`; a PackML change `machine_packml_state` value 2 then 6; a type-46 from stacker 8 with a separator tension (out of RCA scope) and a PackML value (kept); a type-33 active and reset on stacker 7 (`alert_number` 51176); a MES answer (`interface_class_id` 1); a type-34 `mode_activated` `manual`; a type-58; a skewed point (`orig_ts` 400 s after `gateway_ts`); a non-stacking source `de.sz.fa:1.final-seal:1.machine`.
- [ ] **Step 2: Write failing tests**

```python
def test_parse_equipment(): assert parse_equipment("de.sz.cp:1.stacking:7.continuous-data").number == 7
def test_type46_to_tagbatch(parser, lines): ...  # asset_path "de.sz/cp/stacking/7/E", tag "e_stacking_separator_tension", source "mqtt"
def test_deprecated_alias_dedup(parser, lines): assert len([p for p in batch.items if p.tag == "e_stacking_separator_tension"]) == 1
def test_clock_skew_marks_uncertain(parser, lines): assert p.quality == "uncertain" and p.clock_skew and p.timestamp == p.gateway_ts
def test_out_of_rca_scope_keeps_only_state_tags(parser, lines): assert {p.tag for p in batch8.items} == {"machine_packml_state"}
def test_alarm_and_mode(parser, lines): ...  # AlarmEvent station "M", stacker 7, state "active"; ModeEvent mode "manual", state "activated"
@pytest.mark.parametrize("payload,reason", [(b"{", "not_json"), (b"x" * 1_048_577, "too_large"), (b'{"data":{}}', "no_meta"), (MES_ANSWER, "mes_answer"), (TYPE58, "unsupported_type"), (FINAL_SEAL, "not_stacking")])
def test_parse_rejects(parser, payload, reason): r = parser.parse(payload); assert r.events == [] and r.skipped == reason and parser.stats[reason] == 1
```

- [ ] **Step 3: Run** → FAIL. **Step 4: Implement** (`orjson` not required; stdlib `json`). **Step 5: Run** → PASS.
- [ ] **Step 6: Commit** `feat(rca): MAA envelope parser with alias, scope and skew rules`

### Task 4: Time-series store (protocol, in-memory, Timescale) and migration

**Files:**
- Create: `src/rca/core/db.py`, `src/rca/ingest/store.py`, `src/rca/ingest/memory.py`, `src/rca/ingest/timescale.py`, `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_timeseries.py`, `tests/unit/test_store_contract.py`, `tests/integration/test_timescale_store.py`

**Interfaces:**
- Produces `TimeSeriesStore` (Protocol, all async):
  - `write(events: Sequence[BusEvent]) -> None`
  - `list_tags(asset_prefix: str) -> list[TagInfo]` — `TagInfo(asset_path, tag, name: str | None, unit, last_value, last_ts)`
  - `series(asset_path: str, tags: list[str], start: datetime, end: datetime, step_s: int) -> list[Series]` — `Series(tag, points: list[tuple[int, float | None]])` (epoch ms, bucket average; non-numeric excluded)
  - `alarms(stacker: int | None, start, end, alert_type: str | None, limit: int) -> list[AlarmEvent]` newest first
  - `alarm_counts_per_stacker(start, end) -> dict[int, int]` (active activations only)
  - `top_alarms(stacker: int, start, end, limit: int, buckets: int) -> list[TopAlarm]` — `TopAlarm(alert_number, alert_type, text, station, count, buckets: list[int])`
  - `latest_state_inputs(stacker: int) -> StateInputs` — used to warm the state tracker at startup. `StateInputs(packml_state: int | None, packml_state_at: datetime | None, packml_mode: int | None, counters: dict[str, tuple[float, datetime]], last_mode: ModeEvent | None, active_alarms: dict[int, AlarmEvent], last_seen: datetime | None)` lives in `ingest/store.py`.
- `InMemoryStore` implements it for tests; `TimescaleStore(engine: AsyncEngine)`.
- Migration `0001`: tables `tag_points(time timestamptz, asset_path text, tag text, value_num double precision null, value_text text null, quality text, source text, raw_key text, clock_skew bool)` → `create_hypertable('tag_points', by_range('time'))`, index `(asset_path, tag, time desc)`; `alarm_events(time, asset_path, stacker int, station text, alert_number int, alert_type text, text text, state text, event_id text, source text)` hypertable, index `(stacker, time desc)`; `mode_events(time, asset_path, stacker, mode, state, source)` hypertable; `tag_names(asset_path, tag, name, unit, last_value_num, last_value_text, last_ts, primary key(asset_path, tag))` upserted on write. `add_retention_policy(<each hypertable>, INTERVAL '<RETENTION_DAYS> days')` (value read from env in the migration).

- [ ] **Step 1: Write failing contract tests** — parametrized fixture `store` = `InMemoryStore()` (unit) and `TimescaleStore` (integration file reuses the same test functions via `from tests.unit.test_store_contract import *` with an `integration` marker and a DB fixture that runs `alembic upgrade head` on `RCA_TEST_DATABASE_URL`).

```python
async def test_series_buckets_average(store): # two points 10 and 20 in one 60 s bucket → [(bucket_ms, 15.0)]
async def test_top_alarms_counts_and_buckets(store): # 3 activations of 11024 over 24 h, 1 reset → count 3, sum(buckets) == 3, len(buckets) == 24
async def test_alarm_counts_per_stacker_ignores_resets(store)
async def test_list_tags_has_last_value(store)
async def test_latest_state_inputs(store)  # last packml 6 after 2 → packml_state 6
```

- [ ] **Step 2: Run** unit → FAIL. **Step 3: Implement** memory + Timescale (`time_bucket` for series and top-alarm histograms; batch insert with `executemany`). **Step 4: Run** unit → PASS; `docker compose up -d db` (Task 11 file may not exist yet — run `docker run -d --name twin-db -p 127.0.0.1:5433:5432 -e POSTGRES_PASSWORD=dev timescale/timescaledb-ha:pg17` for now) and `uv run pytest -m integration tests/integration/test_timescale_store.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(rca): time-series store with Timescale migration`

### Task 5: Stacker state tracker

**Files:**
- Create: `src/rca/detect/state.py`, `tests/unit/test_state.py`

**Interfaces:**
- Consumes: Task 2 models + template.
- Produces `StateTracker(template, freshness_s: int, clock: SourceClock)`:
  - `apply(event: BusEvent) -> list[StackerState]` — returns the states that changed.
  - `tick() -> list[StackerState]` — re-evaluates freshness and counter stall (called every 5 s).
  - `snapshot() -> list[StackerState]` — all 1..`stacker_count`, unseen ones `unconfirmed`.
  - `warm(stacker: int, inputs: StateInputs) -> None`.
  - `active_alarms` = active minus reset per `(stacker, alert_number)`; `top_alarm` = text of the most recent still-active `alarm`-type alarm.

- [ ] **Step 1: Write failing tests** with the observed stacker-7 sequence

```python
def test_packml_sequence(): # 2 → 4 → 6 → 11 → 6
    assert statuses == ["stopped", "suspended", "running", "stopped", "running"]
def test_manual_mode_is_suspended(): # packml 6 with packml_mode 3 → "suspended"
def test_stale_becomes_unconfirmed(): # last event 301 s before clock.now() → tick() returns unconfirmed
def test_counter_stall_fallback_without_packml(): # counters unchanged 61 s, no packml seen → "stopped"
def test_alarms_never_stop_a_running_stacker(): # 50 alarm activations while packml 6 → status stays "running", active_alarms == 50 minus resets
def test_since_is_transition_time()
```

- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): PackML-based stacker state tracker`

### Task 6: Internal bus and WebSocket hub

**Files:**
- Create: `src/rca/ingest/bus.py`, `src/rca/ingest/hub.py`, `tests/unit/test_hub.py`, `tests/integration/test_bus.py`

**Interfaces:**
- Produces:
  - `bus_topic(event: BusEvent) -> str` — `twin/v1/{asset_path}/{kind}` (asset path for a `TagBatch` = its first item's stacker path `de.sz/cp/stacking/7`).
  - `BusPublisher(settings)` async context manager: `.publish(events: Sequence[BusEvent]) -> None` (aiomqtt to `BUS_HOST`, QoS 0, JSON `model_dump_json()`).
  - `bus_subscribe(settings) -> AsyncIterator[BusEvent]` (topic `twin/v1/#`, reconnect with backoff).
  - `StreamMessage` union sent to browsers: `{"type":"hello","source_mode":…,"states":[StackerState]}`, `{"type":"tags","items":[TagPoint]}`, `{"type":"alarm","item":AlarmEvent}`, `{"type":"mode","item":ModeEvent}`, `{"type":"state","item":StackerState}`, `{"type":"lagged","dropped":int}`.
  - `StreamHub`: `register(filter: StreamFilter) -> ClientQueue`, `unregister(q)`, `broadcast(msg: StreamMessage) -> None` (non-blocking). `StreamFilter(assets: list[str])` — tag batches only for matching asset prefixes; alarms/modes/states always. Queue max 1 000, drop-oldest, then one `lagged` message with the dropped count.

- [ ] **Step 1: Failing tests**

```python
async def test_hub_filters_tags_by_asset()
async def test_hub_always_sends_state()
async def test_hub_drops_oldest_for_slow_client():  # broadcast 1 005 tag messages without reading → first read is {"type":"lagged","dropped":5}, the next 1 000 reads are messages 6…1 005 in order
```
Integration: publish one `AlarmEvent` through `BusPublisher` and receive it from `bus_subscribe` via Mosquitto.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): internal MQTT bus and WebSocket hub`

### Task 7: MQTT source and the ingest worker

**Files:**
- Create: `src/rca/connectors/mqtt.py`, `src/rca/workers/ingest_mqtt.py`, `tests/unit/test_ingest_worker.py`, `tests/integration/test_mqtt_ingest.py`

**Interfaces:**
- Produces:
  - `build_tls_context(ca: str | None, cert: str | None, key: str | None) -> ssl.SSLContext | None` (CA alone → server-verified TLS; cert+key → mutual TLS; none → plain).
  - `MqttSource(settings)`: `messages() -> AsyncIterator[bytes]` — subscribe-only (the class has no publish method), topics from `MQTT_TOPICS`, `aiomqtt.Client(hostname, port, identifier, username, password, ssl_context, clean_start=False, session_expiry_interval=3600)`, reconnect backoff 1, 2, 4 … 30 s, logs each reconnect.
  - `IngestWorker(source: AsyncIterable[bytes], parser: MaaParser, store: TimeSeriesStore, publisher: Publisher, batch_size=500, flush_s=1.0)` with `run() -> None` and `stats -> dict`. Write retried 3× (0.5 s, 1 s, 2 s), then dropped and counted as `write_dropped`. Bus publish failures are logged and counted, never retried.
  - Entry point `python -m rca.workers.ingest_mqtt`.

- [ ] **Step 1: Failing unit tests** with a fake async source, `InMemoryStore` and a fake publisher

```python
async def test_worker_writes_and_publishes(): # 12 fixture lines → store has the stacker-7 points; publisher saw the same events
async def test_worker_survives_bad_payloads(): # interleave b"{" and MES answers → run() completes; stats["skipped"]["not_json"] == 1
async def test_worker_retries_then_drops_batch(): # store.write raises 4× → stats["write_dropped"] == batch length, later batches still written
async def test_mqtt_source_has_no_publish(): assert not hasattr(MqttSource, "publish")
```
Integration: publish the fixture lines to Mosquitto `maa/test`, run the worker 3 s against `TimescaleStore`, assert `list_tags("de.sz/cp/stacking/7")` is non-empty.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): read-only MQTT ingest worker`

### Task 8: CSV replay (prepare + play)

**Files:**
- Create: `src/rca/connectors/replay.py`, `tests/fixtures/mini_bronze.py`, `tests/unit/test_replay.py`

**Interfaces:**
- Produces:
  - `prepare(csv_path: Path, out_path: Path, source_like: str = "de.sz.cp:1.stacking:%") -> int` — DuckDB: `COPY (SELECT CAST(gateway_ts AS BIGINT) AS gateway_ts, msg_source, value FROM read_csv(?, header=true, all_varchar=true, max_line_size=20000000) WHERE msg_source LIKE ? OR msg_destination LIKE ? ORDER BY gateway_ts) TO ? (FORMAT parquet)`; `SET memory_limit='4GB'; SET temp_directory='<out dir>/duckdb_tmp'`. Returns the row count. Keeps both machine publishes and MES answers (the parser drops answers).
  - `play(parquet: Path, publisher: RawPublisher, speed: float = 1.0, start_ms: int | None = None, sleep=asyncio.sleep) -> int` — publishes `value` bytes to topic `maa/{msg_source}`, sleeping `(Δgateway_ts / speed)`, gaps capped at 5 s real time. Returns messages sent.
  - `RawPublisher` to `REPLAY_BROKER_HOST`/`REPLAY_BROKER_PORT`; constructor raises `ReplayTargetError` if `REPLAY_BROKER_HOST == MQTT_LIVE_HOST` (env `MQTT_LIVE_HOST`, the Cybus host recorded for the live profile) or `TWIN_SOURCE_MODE != "replay"`.
  - CLI: `python -m rca.connectors.replay prepare --csv … --out data/replay/stacking.parquet` and `… play --file … --speed 10`.
- `tests/fixtures/mini_bronze.py` writes a 20-row bronze-shaped CSV to `tmp_path` at test time (shuffled times, two stackers, one MES answer) — no CSV is committed.

- [ ] **Step 1: Failing tests**

```python
def test_prepare_sorts_and_filters(tmp_path): n = prepare(csv, out); assert n == 18 and times == sorted(times)
async def test_play_respects_speed(): # Δ 10 s at speed 10 → sleep called with 1.0; Δ 600 s → capped 5.0
def test_replay_refuses_live_broker(monkeypatch): # REPLAY_BROKER_HOST == MQTT_LIVE_HOST → ReplayTargetError
```
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Manual check** — `uv run python -m rca.connectors.replay prepare --csv "../../nov 19 all signals/_Clone__MAA_Query.csv" --out data/replay/stacking.parquet` finishes and prints the row count; record it in the phase report.
- [ ] **Step 6: Commit** `feat(rca): CSV replay prepare and play into the dev broker`

### Task 9: OPC UA client (off by default) + simulator

**Files:**
- Create: `src/rca/connectors/opcua.py`, `src/rca/workers/collector_opcua.py`, `config/opcua-nodes.sim.yaml`, `infra/opcua-sim/Dockerfile`, `tests/unit/test_opcua_map.py`, `tests/unit/test_no_plant_writes.py`, `tests/integration/test_opcua_sim.py`, `tests/integration/opcua_fault.py`

**Interfaces:**
- Produces:
  - `NodeMap` loaded from YAML: `nodes: [{node_id: "ns=2;i=3", asset_path, tag, unit}]`.
  - `OpcuaSource(settings, node_map)`: `points() -> AsyncIterator[TagPoint]` — `asyncua.Client(url)`, `set_security_string(f"{policy},{mode},{cert},{key}")` when policy ≠ None (server cert passed as the 5th element when `OPCUA_SERVER_CERT` is set), `set_user/set_password` when given, `create_subscription(500, handler)`, `subscribe_data_change(nodes)`; handler maps `datachange_notification(node, val, data)` → `TagPoint(source="opcua", quality from StatusCode, timestamp from SourceTimestamp or ServerTimestamp)`. Reconnect backoff 1 → 30 s.
  - Worker `python -m rca.workers.collector_opcua` exits 0 with a log line when `OPCUA_ENABLED=false`; otherwise feeds `IngestWorker`-style batching into the store and bus.
- `infra/opcua-sim/Dockerfile`: `python:3.13-slim`, `pip install "asyncua>=2.1,<2.2"`, `ADD https://raw.githubusercontent.com/IndustriAgents/OPCUA-MCP/57797962/packages/mock-server/opcua_local_server.py /app/`, `CMD ["python","/app/opcua_local_server.py","--endpoint","opc.tcp://0.0.0.0:4840/freeopcua/server/"]`. If the advertised address breaks container-name access, switch the endpoint to `opc.tcp://opcua-sim:4840/freeopcua/server/`.
- `config/opcua-nodes.sim.yaml`: Temperature `ns=2;i=3`, Pressure `i=4`, FlowRate `i=5`, MotorSpeed `i=10`, SystemMode `i=19`, ProductionRate `i=21` under asset `sim/plant/1/M`.

- [ ] **Step 1: Failing tests**

```python
def test_node_map_loads(): assert m.by_id("ns=2;i=3").tag == "temperature"
def test_no_plant_writes():  # scan src/rca/**/*.py text
    banned = ("write_value", "write_values", "call_method", "set_value(", ".publish(")
    offenders = [f for f in files for b in banned if b in text(f) and not allowed(f, b)]
    assert offenders == []   # allowed: ".publish(" only in ingest/bus.py and connectors/replay.py
```
Integration (`docker compose --profile opcua up -d opcua-sim`): `OpcuaSource` yields ≥ 3 points within 5 s; `opcua_fault.py` (test-only, lives under `tests/`) writes `EmergencyStopCommand` (`i=25`) and the next `SystemMode`/event read reflects it.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): read-only OPC UA client and simulator image`

### Task 10: Auth and the REST/WebSocket API

**Files:**
- Create: `src/rca/core/auth.py`, `src/rca/api/deps.py`, `src/rca/api/schemas.py`, `src/rca/api/routers/{meta,assets,tags,series,alarms,stream}.py`, `src/rca/workers/bus_consumer.py`, `src/rca/api/export_openapi.py`, `tests/fixtures/jwt_vector.json`, `tests/unit/test_auth.py`, `tests/unit/test_api.py`, `tests/unit/test_stream.py`, `openapi.json`
- Modify: `src/rca/api/app.py` (lifespan: create store, tracker, hub; warm tracker from `latest_state_inputs`; start `bus_consumer` task feeding tracker + hub and `tick()` every 5 s)

**Interfaces:**
- `Principal(sub: str, name: str, role: Literal["admin","engineer","operator","member"])`; `verify_token(token: str, secret: str, now: float | None = None) -> Principal` (`now` in epoch seconds, for tests) (PyJWT, constraints from Global Constraints; raises `AuthError`). `member` stays accepted until Phase 5 removes it.
- `require_principal` dependency reads `Authorization: Bearer`; WS reads `?token=` and closes with `WS_1008_POLICY_VIOLATION` on failure.
- Routes (all under `/v1`, all need a principal except health and ready):
  - `GET /ready -> {"db": bool, "bus": bool}` — 200 when both are true, else 503
  - `GET /meta -> Meta(source_mode, overview_stackers: list[int], rca_stackers: list[int], freshness_s, version, now: datetime)`
  - `GET /assets -> AssetOverview(area_code="OP100", area_name="Stacking area", stackers: list[StackerSummary(number, path, in_rca_scope, state: StackerState)])`
  - `GET /assets/{stacker} -> StackerDetail(number, path, state, stations: list[StationSummary(code, name, path, tags: list[TagInfo])])`; 404 when not in RCA scope.
  - `GET /tags?asset=<prefix> -> list[TagInfo]`
  - `GET /series?asset=&tags=a,b&start=&end=&step_s= -> list[Series]` — ≤ 10 tags (422 otherwise), `step_s` raised so each series has ≤ 5 000 buckets; `start`/`end` default to the last hour of the source clock.
  - `GET /alarms?stacker=&hours=24&type=&limit=200 -> list[AlarmEvent]` (limit ≤ 1 000)
  - `GET /alarms/per-stacker?hours=24 -> list[StackerAlarmCount(stacker, count)]`
  - `GET /alarms/top?stacker=7&hours=24&limit=5&buckets=24 -> list[TopAlarm]`
  - `WS /stream?token=&assets=<comma list>` — first message `hello` with all states, then hub messages.
- `jwt_vector.json`: `{secret, header, payload, token}` — a fixed token both the Python and TS tests verify.
- `python -m rca.api.export_openapi > openapi.json`.

- [ ] **Step 1: Failing tests**

```python
def test_verify_vector(): assert verify_token(v["token"], v["secret"], now=v["payload"]["iat"] + 10).sub == v["payload"]["sub"]
def test_rejects_expired_wrong_aud_wrong_secret()
async def test_assets_lists_32_with_7_clickable(client): assert len(body["stackers"]) == 32 and [s["number"] for s in body["stackers"] if s["in_rca_scope"]] == [7]
async def test_stacker_detail_404_outside_scope(client): assert (await client.get("/v1/assets/12", headers=auth)).status_code == 404
async def test_series_rejects_11_tags(client)
async def test_requires_token(client): assert (await client.get("/v1/assets")).status_code == 401
async def test_ready_503_when_bus_down(client_no_bus)
async def test_meta_reports_source_mode(client_replay): assert body["source_mode"] == "replay"
async def test_top_alarms_window_uses_source_clock(client_replay)  # data from 2026-11-19 is found with hours=24
async def test_stream_sends_hello_then_state(ws_client)
async def test_stream_rejects_bad_token(ws_client)  # close code 1008
```
- [ ] **Step 2–4:** fail → implement → pass. Export `openapi.json`.
- [ ] **Step 5: Commit** `feat(rca): JWT auth, REST and WebSocket API`

### Task 11: Compose, infra, docs, notices

**Files:**
- Create: `docker-compose.yml`, `infra/db/init.sql`, `infra/mosquitto/mosquitto.conf`, `services/rca-service/Makefile`, `services/rca-service/README.md`, `scripts/dev-replay.ps1`, `THIRD_PARTY_NOTICES.md`
- Modify: `services/rca-service/.env.example`, root `.env.example`

**Interfaces / values:**
- Services: `db` (`timescale/timescaledb-ha:pg17`, `127.0.0.1:5432`, volume `twin-db`, `init.sql` creates databases `blyzk` and `twin`, roles `blyzk_app` and `twin_app` each owning only its database, extensions `timescaledb` and `vector` in `twin`); `mosquitto` (`eclipse-mosquitto:2`, `127.0.0.1:1883`, password file, `allow_anonymous false`); `opcua-sim` (profile `opcua`, `127.0.0.1:4840`); `migrate` (`alembic upgrade head`, one-shot); `ingest-mqtt`, `rca-api` (`127.0.0.1:8080`, `uvicorn rca.api.app:app --host 0.0.0.0 --port 8080`), `collector-opcua` (profile `opcua`), `replay` (profile `replay`, mounts `./nov 19 all signals` read-only and `services/rca-service/data`). Healthchecks on db, mosquitto and rca-api (`/v1/health`). The Next.js app runs on the host with `npm run dev` in Phase 1.
- Makefile targets (and the same steps in `scripts/dev-replay.ps1` for Windows): `up`, `down`, `test`, `test-int`, `replay-prepare`, `replay` (prepare once, then play at `SPEED=10`), `openapi`.
- README: setup with uv and Docker, every env var, connecting a real broker (Cybus host, TLS CA / client cert, least-privilege read-only MQTT user with subscribe ACL only), connecting an OPC UA server later (policy, certs, pinning, read-only account), running the replay. Note: Docker Desktop must be running.
- `THIRD_PARTY_NOTICES.md`: the seven repos from PLAN.md §11 with licence, URL, commit where pinned, and what is used (patterns only / simulator image / dependency).

- [ ] **Step 1:** Write the files. **Step 2:** `docker compose up -d db mosquitto migrate rca-api ingest-mqtt` → `curl http://127.0.0.1:8080/v1/health` returns `{"status":"ok"}`. **Step 3:** `make replay` (or `scripts/dev-replay.ps1`) with `TWIN_SOURCE_MODE=replay` → after 60 s, `GET /v1/assets` (with a dev token from `python -m rca.core.auth dev-token`) shows stacker 7 not `unconfirmed`. **Step 4:** `uv run pytest -m integration -q` → PASS.
- [ ] **Step 5: Commit** `chore(rca): compose stack, replay script, README and notices`

### Task 11b: One database, Alembic only, least-privilege secrets

Added 2026-12-07 (user decision: one system, one database, one migration tool; FastAPI becomes the only database client in a follow-up plan). Also closes the Task 11 review finding that every container received every secret.

**Files:**
- Modify: `infra/db/10-init.sh`, `docker-compose.yml`, `infra/mosquitto/entrypoint.sh`, `services/rca-service/alembic/env.py`, `services/rca-service/alembic/versions/0001_timeseries.py`, `services/rca-service/src/rca/ingest/timescale.py`, `services/rca-service/.env.example`, `scripts/dev-replay.ps1`, `services/rca-service/Makefile`, `services/rca-service/README.md`, `package.json`, root `.env.example`, `app/setup/actions.ts`, `components/setup/setup-wizard.tsx`, `components/setup/setup-screen.tsx`, `PROJECT_SETUP.md`, `README.md`, `CLAUDE.md`
- Create: `services/rca-service/alembic/versions/0002_app_schema.py`, per-container env example files under `infra/env/` (names below), `services/rca-service/tests/integration/test_schemas.py`
- Delete: `drizzle.config.ts`; devDependency `drizzle-kit`; scripts `db:generate`, `db:push`, `db:studio`

**Decisions:**
- One database `blyzk`. Schemas: `public` (app tables, from `db/schema.ts`) and `twin` (plant tables). `CREATE SCHEMA twin` happens in migration 0001.
- Roles created by `10-init.sh` (superuser `postgres`): `blyzk_owner` (LOGIN, owns database `blyzk`, schema `public` and `twin`; runs Alembic), `twin_app` (LOGIN; USAGE on `twin`; `ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA twin GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES` and `USAGE, SELECT ON SEQUENCES`), `blyzk_app` (LOGIN; the same on `public`, interim for Next.js). `REVOKE CONNECT ON DATABASE blyzk FROM PUBLIC`; `GRANT CONNECT` to the three roles. `REVOKE CREATE ON SCHEMA public FROM PUBLIC`. Extensions `timescaledb` and `vector` created by the superuser in `blyzk`. Every password must be non-empty and not `REPLACE_ME`, else the script exits non-zero with a message.
- Alembic: `env.py` uses `MIGRATION_DATABASE_URL` (falls back to `RCA_DATABASE_URL` for local dev), `version_table_schema="public"`. Migration 0001 now creates its tables, hypertables, indexes and retention policies in schema `twin` (edit 0001 in place; nothing is deployed). `TimescaleStore` uses schema-qualified names (`twin.tag_points`, …) through one module constant.
- Migration `0002_app_schema` creates the app tables in `public` exactly as `db/schema.ts` defines them today. Source of truth for the DDL: run `npx drizzle-kit export --dialect postgresql --schema ./db/schema.ts` once (before deleting drizzle-kit) and translate its SQL into `op.execute` statements, keeping every column, default, FK with ON DELETE, index and partial unique index. Downgrade drops them.
- The two chains are independent Alembic branches (ruling after review): `0002_app_schema` is branch `app` (`down_revision = None`), `0001_timeseries` is branch `twin`. The Compose `migrate` service runs `alembic upgrade heads`; the setup wizard runs `alembic upgrade app@head`, which works on plain Postgres without TimescaleDB.
- Existing deployments that were created by `drizzle-kit push` (CloudHike) are adopted with `alembic stamp app@head` after a manual check; document this in PROJECT_SETUP.md. Never run destructive SQL against them.
- Secrets per container (Compose `env_file`, all git-ignored, each with a committed `*.example`):
  - `infra/env/db.env` — `POSTGRES_PASSWORD`, `BLYZK_OWNER_PASSWORD`, `TWIN_APP_PASSWORD`, `BLYZK_APP_PASSWORD` (db container only)
  - `infra/env/mosquitto.env` — `MOSQUITTO_USERNAME`, `MOSQUITTO_PASSWORD` (mosquitto only)
  - `infra/env/migrate.env` — `BLYZK_OWNER_PASSWORD` (migrate only)
  - `infra/env/twin-app.env` — `TWIN_APP_PASSWORD` (rca-api, ingest-mqtt, collector-opcua, replay)
  - `services/rca-service/.env` — non-database settings and the MQTT/bus credentials (rca-api, ingest-mqtt, collector-opcua, replay); no Postgres passwords.
  The entrypoints build `RCA_DATABASE_URL=postgresql+asyncpg://twin_app:…@db:5432/blyzk` and `MIGRATION_DATABASE_URL=postgresql+asyncpg://blyzk_owner:…@db:5432/blyzk`. `db` and `mosquitto` never see `RCA_SHARED_SECRET`.
- New Compose volume name `blyzk-db` (the old `twin-db` volume is left alone; README says how to remove it).
- `dev-replay.ps1` and `make up` refuse to start while any env file still contains `REPLACE_ME`; they copy missing `.env` files from their examples first.
- Next.js: remove drizzle-kit and its scripts; add `"db:migrate": "docker compose run --rm migrate"`. `db/index.ts` is unchanged (Drizzle stays as a query library until the follow-up plan). Root `.env.example`: `DATABASE_URL=postgresql://blyzk_app:REPLACE_ME@127.0.0.1:5432/blyzk` for the laptop; drop `DIRECT_URL` from the example (keep the `create-admin` fallback code). The setup wizard's "create tables" step runs `uv run alembic upgrade app@head` in `services/rca-service` with `MIGRATION_DATABASE_URL` from `DIRECT_URL || DATABASE_URL`; its error text and `setup-screen.tsx` point to `npm run db:migrate`.

- [ ] **Step 1: Failing test** `tests/integration/test_schemas.py` (marked `integration`): after `alembic upgrade head` on a fresh database, the `twin` schema holds `tag_points`, `alarm_events`, `mode_events`, `tag_names`; `public` holds every table in `db/schema.ts` (users, sessions, dashboards, agents, agent_browsers, widgets, agent_schedules, agent_tasks, agent_messages, agent_approvals, ai_usage); connecting as `twin_app` can insert into `twin.tag_points` but gets permission denied on `public.users`; `blyzk_app` the reverse. Run → FAIL.
- [ ] **Step 2:** Implement the init script, migrations, store schema qualification and env split. Run the Task 4 contract tests and the new test against a fresh database → PASS.
- [ ] **Step 3:** Next.js changes; `npm test` and `npm run build` → pass.
- [ ] **Step 4: End-to-end:** `docker compose down` (no `-v`), `scripts/dev-replay.ps1` → stack healthy on volume `blyzk-db`; `/v1/assets` shows stacker 7 not `unconfirmed` within 60 s; `docker compose exec rca-api env` shows no `POSTGRES_PASSWORD`, `BLYZK_OWNER_PASSWORD` or `BLYZK_APP_PASSWORD`; `docker compose exec mosquitto env` shows no `RCA_SHARED_SECRET`; with `DATABASE_URL` pointed at the local `blyzk` database, `npm run create-admin` creates an admin and `npm run dev` signs in.
- [ ] **Step 5: Commit** `feat(db): one database, Alembic only, per-container secrets`

### Task 12: Next.js contract, token and BFF routes

**Files:**
- Create: `lib/rca/api-types.ts` (generated), `lib/rca/token.ts`, `lib/rca/token.test.ts`, `lib/rca/client.ts`, `app/api/rca/[...path]/route.ts`, `app/api/rca/stream-token/route.ts`
- Modify: `package.json` (devDependency `openapi-typescript@^7.13.0`, script `"rca:types": "openapi-typescript services/rca-service/openapi.json -o lib/rca/api-types.ts"`), root `.env.example` (`RCA_API_URL=http://127.0.0.1:8080`, `RCA_WS_PUBLIC_URL=ws://127.0.0.1:8080/v1/stream`, `RCA_SHARED_SECRET=`)

**Interfaces:**
- `mintRcaToken(user: { id: string; name: string; role: string }, now?: number) -> string` — HS256 with `node:crypto` `createHmac` (no new runtime dependency), claims per Global Constraints.
- `rcaFetch<T>(path: string, user: AuthUser, init?: RequestInit) -> Promise<{ ok: true; data: T } | { ok: false; status: number }>` — server-only (`import "server-only"` is not used in the repo; put a top-of-file comment and keep it out of client imports), `cache: "no-store"`, 5 s timeout via `AbortSignal.timeout(5000)`; network failure → `{ ok: false, status: 503 }`.
- BFF `GET` only in Phase 1, allowlist of first path segments `["meta","assets","tags","series","alarms"]`; anything else 404; session via `getSession()` (401 when missing); forwards the query string; returns rca-api's status and JSON. `params: Promise<{ path: string[] }>`.
- `GET /api/rca/stream-token` → `{ token, url: process.env.RCA_WS_PUBLIC_URL }`, `Cache-Control: no-store`.

- [ ] **Step 1: Failing test** `lib/rca/token.test.ts` — reads `services/rca-service/tests/fixtures/jwt_vector.json`, asserts `mintRcaToken(vectorUser, vector.payload.iat * 1000)` equals `vector.token`; a second test asserts `exp - iat === 60`.
- [ ] **Step 2:** `npm test` → FAIL. **Step 3:** Implement; run `npm run rca:types`. **Step 4:** `npm test` → PASS; `npm run build` → success.
- [ ] **Step 5: Commit** `feat(plant): typed rca client, signed tokens and BFF routes`

### Task 13: Status tokens, copy and the stream hook

**Files:**
- Create: `lib/rca/status.ts`, `lib/rca/status.test.ts`, `lib/rca/copy.ts`, `hooks/use-rca-stream.ts`
- Modify: `app/globals.css` (tokens `--status-running`, `--status-stopped`, `--status-suspended`, `--status-unknown` and their `-foreground` pairs, light and dark, mapped in `@theme` as `--color-status-*` so `bg-status-running` works)

**Interfaces:**
- `STATUS_META: Record<StackerStatus, { label: string; icon: LucideIconName; tileClass: string; dotClass: string }>` — labels "Running", "Stopped", "Suspended", "No data"; unconfirmed tiles use a hatched pattern class (`bg-status-unknown` + `[background-image:repeating-linear-gradient(...)]` from a token) so status is never colour-only.
- `statusCounts(states: StackerState[]) -> Record<StackerStatus, number>`; `formatFreshness(lastSeen: string | null, now: Date) -> string`.
- `useRcaStream({ assets }: { assets?: string[] }) -> { connected: boolean; states: Map<number, StackerState>; lastTags: Map<string, TagPoint>; subscribe(fn: (msg: StreamMessage) => void): () => void }` — fetches `/api/rca/stream-token`, opens the WebSocket, reconnect backoff 1 → 30 s with a fresh token each time, closes on unmount, pauses while `document.visibilityState === "hidden"` for > 60 s.
- `copy.ts`: page titles, empty states ("The twin service isn't reachable. Check that rca-api is running."), badges ("Read-only — no PLC writes", "Live", "Replay · 19 Nov 2026" built from meta), tooltip "Not in pilot".

- [ ] **Step 1: Failing tests** — `statusCounts` on 32 states; `formatFreshness` ("5 s", "4 min", "No data"); every status has a label and icon.
- [ ] **Step 2–4:** fail → implement → pass; `npm run build`.
- [ ] **Step 5: Commit** `feat(plant): status tokens, copy and live stream hook`

### Task 14: Plant overview, stacker page, sidebar and header

**Files:**
- Create: `components/plant/{stacker-grid,alarms-per-stacker,top-alarms,source-badge,readonly-badge,station-list,plant-unavailable}.tsx`, `app/dashboard/(workspace)/plant/page.tsx`, `app/dashboard/(workspace)/plant/stackers/[stacker]/page.tsx`
- Modify: `components/dashboard/app-sidebar.tsx` (new `SidebarGroup` labelled "Plant" with Overview `/dashboard/plant` (icon `Factory`) and Live trends `/dashboard/plant/trends` (icon `Activity`), same `NAV_ITEM_CLASS`), `components/dashboard/dashboard-header.tsx` (`pathname.startsWith("/dashboard/plant")` → "Plant")

**Behaviour (from the spec and the approved mock):**
- Overview server component: `requireUser()`, then `rcaFetch` for `meta`, `assets`, `alarms/per-stacker?hours=24`, `alarms/top?stacker=7&hours=24` in parallel; any failure → `<PlantUnavailable />`. Client children get initial data and update from `useRcaStream`.
- Header row: eyebrow "Battery manufacturing / OP100", title "Stacking area", `<SourceBadge meta>` (Live with a pulsing dot, or Replay with the replayed date), `<ReadonlyBadge>`.
- `<StackerGrid>`: 8 × 4 tiles numbered 01–32, counts row (Running / Stopped / Suspended / No data), "32 mapped · {freshness}". Tile 7 is a `Link` to `/dashboard/plant/stackers/7` with a focus ring; other tiles are non-interactive with `Tooltip` "Not in pilot" and `aria-disabled`. Each tile shows number + status icon, ≥ 44 px tall.
- `<AlarmsPerStacker>`: horizontal bars of the top 8 stackers by count (last 24 h of the source clock), total above.
- `<TopAlarms>`: five rows for stacker 7 — alert number, station + text, a 24-cell heat strip (`buckets`), count.
- Stacker page: 404 unless `stacker` is in `meta.rca_stackers`; state header, `<StationList>` (stations with tags and live last values from the stream), link "Open trends" → `/dashboard/plant/trends?asset=<station path>`.

- [ ] **Step 1:** Implement. **Step 2:** `npm run build` → success. **Step 3: Browser check** with the replay running: overview shows 32 tiles, stacker 7 not "No data", only 7 clickable (keyboard Tab reaches only tile 7), alarm bars and top alarms filled, Replay badge visible; dark mode tokens readable; at 390 px width the grid wraps to 4 columns without overflow. Stop rca-api → page shows the unavailable message, no crash.
- [ ] **Step 4: Commit** `feat(plant): stacking area overview and stacker 7 page`

### Task 15: Live trends

**Files:**
- Create: `components/plant/trend-chart.tsx`, `components/plant/tag-picker.tsx`, `app/dashboard/(workspace)/plant/trends/page.tsx`

**Interfaces:**
- Page reads `searchParams: Promise<{ asset?: string; tags?: string }>`; default asset `de.sz/cp/stacking/7`; loads `tags?asset=` and `series` for the chosen tags (default: the three separator tensions); range buttons 15 min / 1 h / 6 h (source clock).
- `<TrendChart series anomalyBands={[]} />` — recharts `LineChart` via `components/ui/chart.tsx`, one line per tag (≤ 10), `Brush` for zoom, `ReferenceArea` for each band (`{start, end, tag?}`; empty until Phase 2), live points appended from `useRcaStream({ assets: [asset] })` and trimmed to the window.
- `<TagPicker>`: searchable list (existing `combobox`/`command`) grouped by station, max 10 selected; selection is kept in the URL.

- [ ] **Step 1:** Implement. **Step 2:** `npm run build`. **Step 3: Browser check** with replay at 10×: lines move, Brush zoom works, picking an 11th tag is refused with a message, URL keeps the selection on reload.
- [ ] **Step 4: Commit** `feat(plant): live multi-tag trends`

### Task 16: Phase 1 verification and docs

**Files:**
- Modify: `CLAUDE.md` (file map for services/, infra/, lib/rca, components/plant, plant routes, env vars, deps; Progress Log line), `README.md` (Plant section + link to the rca-service README), `docs/rca/PLAN.md` (Phase 1 status line)

- [ ] **Step 1:** `uv run pytest -q` and `uv run pytest -m integration -q` (compose up) → all pass; record counts.
- [ ] **Step 2:** `npm test` and `npm run build` → pass.
- [ ] **Step 3:** End-to-end: `docker compose up -d`, replay at 10×, `npm run dev`, sign in, open Plant → Overview and Live trends; screenshot both for the phase report.
- [ ] **Step 4:** Commit `docs(rca): phase 1 complete` and report: files changed, how to run, test results, open decisions.
