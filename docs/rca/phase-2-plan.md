# RCA Phase 2 — Stops, anomalies, incidents, alarm journal — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every real stop on the RCA-scope stacker gets a record (stop → incident with alarms, mode changes, PackML transitions and anomalies on one time axis), written by a new `rca-detect` worker, served by rca-api, and shown in blyzk as a priority-stop banner, incident list and detail, alarm journal and anomaly bands on trends.

**Architecture:** `rca-detect` (new container, same image) subscribes to the internal bus, runs `StateTracker → StopDetector → IncidentBuilder` plus per-tag anomaly detectors inside one pure `DetectPipeline`, writes `twin.stops/incidents/anomalies` (migration 0004) through a new `DerivedStore`, publishes `incident`/`anomaly`/`heartbeat` on the bus, catches up from the store on start, holds a Postgres advisory lock and runs retention on the source clock. rca-api forwards the new kinds to the WebSocket, serves read endpoints and the one write (dismiss). Next.js reaches them through the BFF (one narrow POST).

**Tech Stack:** unchanged from Phase 1 (Python 3.11+/uv, FastAPI, Pydantic v2, SQLAlchemy async + asyncpg, Alembic, aiomqtt, structlog, pytest; Next.js 16.2, React 19.2, recharts 3, shadcn base-nova on @base-ui/react, openapi-typescript). No new dependencies.

**Spec:** `docs/rca/phase-2-design.md` (approved 2026-12-07, 30-day retention). Parent: `docs/rca/PLAN.md`. Phase 1: `docs/rca/phase-1-plan.md`, `docs/rca/phase-1-report.md`.

**Status (2026-12-08): executed.** 18 tasks (Task 18 was added after the first acceptance run) plus a final review fix wave; results in `docs/rca/phase-2-report.md`. Where this plan and the code differ, the code and the design win: signatures named below that the fix wave removed or added are marked in place, and the plan's Task 12 wording that the overview banner is not mounted after a failed incidents read was overruled (the banner is always mounted).

## Global Constraints

- **No write path to the plant.** `tests/unit/test_no_plant_writes.py` keeps passing unchanged: `.publish(` only in `ingest/bus.py` and `connectors/replay.py`, `aiomqtt.Client` only there and in `connectors/mqtt.py`. rca-detect publishes only through `BusPublisher` (local-only allowlist, `require_local_broker`).
- UTC everywhere. "Now" for windows, incident timing and retention is the **source clock** (`SourceClock`): wall clock in `live`, newest event time in `replay`.
- PackML (option A): Stopped **2, 7, 8, 9, 10, 11** is `stopped` whatever the mode; `suspended_modes` (2, 3) only turn Execute (6) into `suspended`; suspended states 1, 3, 4, 5, 12, 13, 14, 15 stay `suspended`.
- A stop **starts** when the status becomes `stopped` and **ends** at the next PackML Execute (6) in any mode; counter fallback ends it when a counter advances. `started_at` = time of the PackML point that entered stopped (fallback: last counter change + `counter_stall_s`); `ended_at` = time of the Execute point (fallback: the counter point that advanced). Staleness never starts or ends a stop; a stale gap during a stop sets `data_gap = true`. Identity `(stacker, started_at)`.
- `stop_min_s` = **30**, `incident_merge_s` = **120**. `first_alarm` = first non-ignored `alarm`-class activation from **120 s before** the start to **5 s after**; `alarm_count` = non-ignored `alarm`-class activations from 120 s before the start to the end. `manual` = mode 2 or 3 at start or at any time during the stop.
- Incident created when a stop reaches 30 s while running (checked on every event and on the **5-s** tick) or ends with duration ≥ 30 s. Any stop starting within 120 s of the end of the stacker's latest **non-dismissed** incident joins it; a short stop before an incident is only logged; dismissed incidents absorb nothing.
- Incident id: `uuid5(INCIDENT_NAMESPACE, f"{stacker}|{first_stop.started_at.astimezone(UTC).isoformat()}")`.
- Timeline window `[started_at − 10 min, (ended_at or now) + 2 min]`; ignored alarms and `info` alarms hidden by default.
- Anomalies only on RCA-scope stackers, only numeric process tags (not counters, PackML, production rates, remaining-material tags), only while `running`. Defaults: rolling z-score 30-min window, min 60 samples, |z| ≥ 4 for ≥ 3 consecutive samples; EWMA α = 0.05 on mean and variance, > 4σ for ≥ 3 consecutive samples; threshold `min`/`max` (none configured).
- Retention **`RETENTION_DAYS=30`** (Settings, every `.env.example`, README, `0001` fallback). Migration 0004 removes Timescale retention policies; rca-detect runs retention **every hour** on the source clock.
- rca-detect: heartbeat on the bus every **30 s** (not stored), stats log every **60 s**, exits non-zero on a dead task. `/v1/meta.detect_last_seen`; UI shows "Detection paused" when older than **5 min**.
- Single writer: `pg_try_advisory_lock` with fixed key `DETECT_LOCK_KEY = 0x52434144`; `recompute` exits with exactly `stop rca-detect first (docker compose stop rca-detect)` when it can't take the lock.
- Dismiss: `POST /v1/incidents/{id}/dismiss {reason}` 1–500 chars → 200 with the incident, 409 if already dismissed, any signed-in user, token `sub`/`name` stored. rca-api's only write. rca-detect never overwrites a dismissal.
- BFF: allowlist adds `stops`, `incidents`, `anomalies`; POST only for `incidents/<uuid>/dismiss` with a JSON body ≤ 2 KB; everything else GET-only.
- Next.js: Server Components by default; shadcn components (base-ui) from `components/ui`; theme tokens only, no inline colours; copy in `lib/rca/copy.ts`; `params`/`searchParams` are Promises; no `NEXT_PUBLIC_` for rca URLs. After every Next.js task: `npm test`, `npx tsc --noEmit`, `npm run build` pass.
- Python: integration tests marked `integration`; test containers TimescaleDB `RCA_TEST_DATABASE_URL=postgresql://postgres:dev@127.0.0.1:5433/postgres`, Mosquitto `RCA_TEST_BUS_HOST=127.0.0.1 RCA_TEST_BUS_PORT=1884`. Entrypoints set the Windows selector loop like `workers/ingest_mqtt.py:main`. `uv run ruff check src tests` clean after every Python task. Any task that changes the API contract regenerates `openapi.json` (`test_committed_openapi_is_current`).
- **Modular, reuse first (user requirement 2026-12-07).** Before writing new code, look for an existing module, helper or
  component that does the job and extend it instead of duplicating it. Each file has one responsibility and a small typed
  interface. Python: reuse `StateTracker`, `SourceClock`/`trusted_time`, the stores, `BusPublisher`/`bus_subscribe`, the
  ingest worker's batching/retry/stats/fatal-task patterns and entrypoint style (extract a shared helper rather than copy
  it), the API's deps/auth/validation helpers. Next.js: reuse `rcaFetch` and the typed client helpers, `use-rca-stream`,
  `use-polled-json`, `StatusIcon`/`STATUS_META`, `SourceBadge`, `ReadonlyBadge`, `PlantUnavailable`, `formatUtcTime`,
  `TrendChart`, the BFF route, and `components/ui/*` primitives; shared presentational pieces (status badges, time
  ranges, empty/error states, tables) live in one place under `components/plant/` and are used by every page that needs
  them. Pure logic goes in `lib/rca/*.ts` with `node --test` tests, not inside components. Copy-pasted logic blocks are a
  review finding (Important).
- Work on branch `main`; commit after every task.

## Review Focus

1. **Several PackML points in one message** (2 then 6 inside one `TagBatch`, or out of order) → exactly one stop with the data times, never a missed stop. Test in Task 6 (`test_batch_with_stop_and_restart_records_one_stop`).
2. **Duplicate events** (QoS 0 re-delivery, the catch-up overlap with buffered bus events) → no second stop, `alarm_count` not doubled, detector windows not fed twice. Test in Task 6 (`test_duplicate_events_do_not_double_count`).
3. **Constant or near-constant process values** (std = 0, many tags on this stream sit at 0) → no anomaly, no division by zero. Test in Task 5 (`test_constant_signal_never_flags`).
4. **Retention right after start in replay mode** (clock has seen no event yet, wall clock is weeks past 19 Nov) → nothing is deleted until the source clock has observed data; then the cutoff is newest replayed time − 30 days. Test in Task 7 (`test_retention_waits_for_source_clock`).
5. **Dismissal racing rca-detect** (an open incident is dismissed, then rca-detect updates it with the next stop/end/resolve) → it stays `dismissed` with who/why/when. Test in Task 2 (`test_upsert_keeps_dismissal`, memory + Timescale).

---

## File Structure

```
services/rca-service/
  config/stacker.yaml                     + alarm_ignore, stop_min_s, incident_merge_s, anomaly
  alembic/versions/0004_incidents.py      derived tables, drop of retention policies, twin.drop_raw_chunks()
  src/rca/core/models.py                  + Stop, Incident, Anomaly, IncidentEvent, AnomalyEvent, HeartbeatEvent, BusMessage, id helpers
  src/rca/core/template.py                + AlarmIgnoreRule, IgnoreSpec, anomaly params, stop/incident params
  src/rca/core/clock.py                   + SourceClock.observed
  src/rca/core/lock.py                    WriterLock (advisory lock) + InMemoryWriterLock
  src/rca/ingest/store.py, memory.py, timescale.py   + iter_events, points, modes, drop_raw_before; alarm filters
  src/rca/ingest/derived.py               DerivedStore protocol, errors, DeleteCounts
  src/rca/ingest/derived_memory.py        InMemoryDerivedStore
  src/rca/ingest/derived_timescale.py     TimescaleDerivedStore
  src/rca/ingest/bus.py, hub.py           BusMessage topics/subscribe; IncidentMessage, AnomalyMessage
  src/rca/detect/state.py                 option-A rule, StackerView
  src/rca/detect/stops.py                 StopDetector
  src/rca/detect/incidents.py             IncidentBuilder, incident_title
  src/rca/detect/anomaly.py               Detector protocol, RollingZScore, Ewma, Threshold, AnomalyEngine
  src/rca/detect/pipeline.py              DetectPipeline (dedupe, ordering, emit window)
  src/rca/detect/timeline.py              build_timeline (pure)
  src/rca/workers/detect.py               DetectWorker, catch_up, recompute CLI, entrypoint
  src/rca/workers/bus_consumer.py         derived kinds → hub, detect_last_seen
  src/rca/api/routers/stops.py incidents.py anomalies.py   new; alarms.py, meta.py changed
  tests/unit/test_template.py test_state.py test_models.py test_derived_contract.py test_stops.py
    test_incidents.py test_anomaly.py test_pipeline.py test_detect_worker.py test_timeline.py
    test_api_incidents.py test_api_alarms.py test_stream.py test_bus_consumer.py
  tests/integration/test_derived_timescale.py test_detect_fault.py (+ test_timescale_store.py changes)
docker-compose.yml (rca-detect), infra/env/migrate.env.example, services/rca-service/.env.example, Makefile, scripts/dev-replay.ps1, README.md
lib/rca/proxy-path.ts (+test), client.ts, api-types.ts (generated), stream.ts (+test), copy.ts,
lib/rca/incidents.ts (+test), timeline.ts (+test), journal.ts (+test), trends.ts (+test)
app/api/rca/[...path]/route.ts
components/plant/priority-stop-banner.tsx detection-notice.tsx recent-incidents.tsx incident-table.tsx
  incident-status-badge.tsx incident-timeline.tsx incident-live-refresh.tsx dismiss-incident-dialog.tsx alarm-journal.tsx
  trends-view.tsx (changed)
app/dashboard/(workspace)/plant/page.tsx, stackers/[stacker]/page.tsx, trends/page.tsx (changed)
app/dashboard/(workspace)/plant/incidents/page.tsx, incidents/[id]/page.tsx, alarms/page.tsx (new)
components/dashboard/app-sidebar.tsx
docs/rca/phase-2-report.md, CLAUDE.md, README.md, docs/rca/PLAN.md
```

Python commands run from `services/rca-service`. Unit: `uv run pytest tests/unit -q`. Integration: start the two test containers (README "Development"), set the `RCA_TEST_*` variables, `uv run pytest -m integration -q`.

**Page verification (Tasks 12–16), no browser available:** with the compose stack (incl. `rca-detect`) and replay running, `npm run dev`; create a session row for an existing user and fetch server-rendered HTML:
```powershell
$t = python -c "import secrets;print(secrets.token_urlsafe(32))"
$h = python -c "import hashlib,sys;print(hashlib.sha256(sys.argv[1].encode()).hexdigest())" $t
docker compose exec -T db psql -U postgres -d blyzk -c "INSERT INTO public.sessions (id, user_id, expires_at) SELECT '$h', id, now() + interval '1 hour' FROM public.users ORDER BY created_at LIMIT 1"
curl.exe -s -b "session_token=$t" http://127.0.0.1:3000/<page> | Select-String '<expected copy>'
docker compose exec -T db psql -U postgres -d blyzk -c "DELETE FROM public.sessions WHERE id = '$h'"
```
Each page task lists the strings to find and the human browser checks for the phase report.

---

### Task 1: Template rules — PackML option A, ignore list, detector and incident parameters

**Files:**
- Modify: `src/rca/detect/state.py` (`_evaluate`), `src/rca/core/template.py`, `config/stacker.yaml`
- Test: `tests/unit/test_state.py`, `tests/unit/test_template.py`

**Interfaces:**
- Produces in `core/template.py` (all frozen):
  - `AlarmIgnoreRule(pattern: str | None = None, alert_number: int | None = None, reason: str)` — exactly one of `pattern`/`alert_number`; `pattern` must compile with `re.IGNORECASE | re.DOTALL` (the DOTALL flag came with the final fix wave, so `.` matches a line break like Postgres' `~*` does) and must not contain `(?` (keeps Python `re` and Postgres `~*` in step, Task 10).
  - `IgnoreSpec(patterns: tuple[str, ...] = (), numbers: tuple[int, ...] = ())`.
  - `ZScoreParams(window_s: int = 1800, min_samples: int = 60, z: float = 4.0, consecutive: int = 3, min_std: float = 0.01)`, `EwmaParams(alpha: float = 0.05, sigma: float = 4.0, consecutive: int = 3, min_samples: int = 60, min_std: float = 0.01, rebaseline_s: float = 1800)`, `ThresholdParams(min: float | None = None, max: float | None = None)`.
  - `AnomalyRule(tag_pattern: str, zscore: ZScoreParams | None = ZScoreParams(), ewma: EwmaParams | None = EwmaParams(), threshold: ThresholdParams | None = None)`; `AnomalyConfig(exclude_patterns: list[str], rules: list[AnomalyRule])`.
  - `StackerTemplate` gains `stop_min_s: int = 30`, `incident_merge_s: int = 120`, `alarm_ignore: list[AlarmIgnoreRule] = []`, `anomaly: AnomalyConfig` (default: excludes below, one rule `.*`), and methods `ignore_reason(alert_number: int, text: str) -> str | None` (first matching rule's reason), `ignore_spec -> IgnoreSpec` (property), `is_process_tag(tag: str) -> bool` (False for `packml.state_tag`, `packml.mode_tag`, `counter_tags`, and any `anomaly.exclude_patterns` match), `anomaly_rule(tag: str) -> AnomalyRule | None` (first `rules` match).
- `config/stacker.yaml` additions (on the engineer review list, comment says so): `stop_min_s: 30`, `incident_merge_s: 120`, `alarm_ignore` with reasons for the four drafts `duplex detection not enabled`, `double[- ]sheet detection not`, `camera (is )?not (on|turned on|running automatically)`, `not in auto(matic)? operation`; `anomaly.exclude_patterns: ['_production_rate$', '_count$', 'remaining|_quantity$']`, `anomaly.rules: [{tag_pattern: '.*'}]`. **Superseded by `config/stacker.yaml`** (the file is the source): the camera pattern ends in `( |/|$)` so that "camera not online" is not ignored, and the remaining-material exclusion is `_remain(ing)?(_|$)|_quantity$`.
- `StateTracker._evaluate` rule: PackML state in `suspended` → `suspended`; in `running` → `suspended` if mode in `suspended_modes` else `running`; in `stopped` → `stopped`. Counter fallback unchanged.

- [ ] **Step 1: Write failing tests**

```python
# test_state.py (existing suspended tests use state 6 and keep passing)
def test_stopped_in_manual_is_stopped(tracker):
    tracker.apply(batch(point("machine_packml_state", 2, at(0)), point("machine_packml_mode", 3, at(0))))
    assert state_of(tracker).status == "stopped"
def test_stopped_in_maintenance_is_stopped(tracker):  # state 11, mode 2 → "stopped"
def test_held_in_production_stays_suspended(tracker):  # state 4, mode 1 → "suspended"
# test_template.py
def test_ignore_reason_matches_drafts_case_insensitive(tpl):
    assert tpl.ignore_reason(1, "W/Duplex Detection NOT enabled") is not None
    assert tpl.ignore_reason(1, "Alarm/C stacking_camera is not turned on") is not None
    assert tpl.ignore_reason(51176, "Alarm/E-stacking_No.1 separator unwinding correction motor limit alarm") is None
def test_ignore_by_alert_number():  # rule {alert_number: 42, reason: "x"} → ignore_reason(42, "any") == "x"
def test_ignore_rule_needs_exactly_one_matcher()  # both or neither → ValidationError
def test_ignore_pattern_rejects_inline_groups()   # "(?i)duplex" → ValidationError
def test_ignore_spec(tpl): assert len(tpl.ignore_spec.patterns) == 4 and tpl.ignore_spec.numbers == ()
def test_is_process_tag(tpl):
    assert tpl.is_process_tag("e_stacking_separator_tension")
    assert not any(tpl.is_process_tag(t) for t in ("machine_packml_state", "machine_packml_mode", "anode_cut_count", "anode_production_rate"))
def test_defaults(tpl): assert (tpl.stop_min_s, tpl.incident_merge_s) == (30, 120) and tpl.anomaly_rule("x").zscore.z == 4.0
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_state.py tests/unit/test_template.py -q` → FAIL.
- [ ] **Step 3: Implement** the models, methods, yaml and the `_evaluate` change; update the `StateTracker` docstring.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q` → PASS (all existing tests included).
- [ ] **Step 5: Commit** `feat(rca): PackML option A, alarm ignore list and detector parameters`

### Task 2: Derived-data models, migration 0004, stores and 30-day retention defaults

**Files:**
- Modify: `src/rca/core/models.py`, `src/rca/core/clock.py`, `src/rca/core/settings.py` (`RETENTION_DAYS: int = 30`), `src/rca/ingest/store.py`, `memory.py`, `timescale.py`, `alembic/versions/0001_timeseries.py` (fallback `"30"`), `services/rca-service/.env.example` and `infra/env/migrate.env.example` (`RETENTION_DAYS=30`), `services/rca-service/README.md` (default `30`), `tests/unit/test_settings.py` (`== 30`), `tests/unit/test_store_contract.py`, `tests/integration/test_timescale_store.py`
- Create: `alembic/versions/0004_incidents.py`, `src/rca/ingest/derived.py`, `derived_memory.py`, `derived_timescale.py`, `tests/unit/test_derived_contract.py`, `tests/integration/test_derived_timescale.py`
- Test: `tests/unit/test_models.py`, `tests/unit/test_clock.py`

**Interfaces:**
- `core/models.py`:
  - `DerivedSource = Literal["live","replay"]`, `IncidentStatus = Literal["open","resolved","dismissed"]`, `DetectorName = Literal["zscore","ewma","threshold"]`; `derived_source(source: Source) -> DerivedSource` (`"replay"` → `"replay"`, else `"live"`).
  - `Stop(id: UUID, stacker: int, started_at, ended_at: AwareDatetime | None = None, duration_s: float | None = None, packml_state: int | None, packml_mode: int | None, manual: bool = False, first_alarm: str | None = None, alarm_count: int = 0, short: bool = False, data_gap: bool = False, source: DerivedSource, incident_id: UUID | None = None)`
  - `Incident(id: UUID, stacker: int, title: str, started_at, ended_at: AwareDatetime | None, downtime_s: float, stop_count: int, manual: bool, status: IncidentStatus, dismissed_by: str | None = None, dismissed_by_sub: str | None = None, dismissed_at: AwareDatetime | None = None, dismiss_reason: str | None = None, source: DerivedSource, created_at: AwareDatetime | None = None, updated_at: AwareDatetime | None = None)` — the store always returns `created_at`/`updated_at` set (wall clock).
  - `Anomaly(id: UUID, stacker: int, asset_path: str, tag: str, detector: DetectorName, started_at, ended_at: AwareDatetime | None = None, peak: float, score: float, direction: Literal["high","low"], source: DerivedSource)`
  - `IncidentEvent(kind="incident", asset_path: str, item: Incident)` (stacker path `de.sz/cp/stacking/7`), `AnomalyEvent(kind="anomaly", item: Anomaly)`, `HeartbeatEvent(kind="heartbeat", sent_at: AwareDatetime)`; `DerivedEvent` and `BusMessage = Annotated[TagBatch | AlarmEvent | ModeEvent | IncidentEvent | AnomalyEvent | HeartbeatEvent, Field(discriminator="kind")]`. `BusEvent` stays the raw union.
  - `STOP_NAMESPACE`, `INCIDENT_NAMESPACE`, `ANOMALY_NAMESPACE = uuid5(NAMESPACE_URL, "urn:blyzk:twin:{stop|incident|anomaly}")`; `stop_id(stacker, started_at) -> UUID`, `incident_id(stacker, first_stop_started_at) -> UUID`, `anomaly_id(stacker, tag, detector, started_at) -> UUID` — key strings `f"{stacker}|{ts.astimezone(UTC).isoformat()}"` (anomaly: `f"{stacker}|{tag}|{detector}|{iso}"`).
- `SourceClock.observed -> bool` (True once `observe` was called).
- `TimeSeriesStore` gains (memory + Timescale):
  - `iter_events(stackers: list[int], start, end) -> AsyncIterator[BusEvent]` — every stored tag point (as a one-point `TagBatch`, `gateway_ts = timestamp`, `unit=None`), alarm and mode of those stackers with `start <= time < end`, ordered by `(time, kind)` with modes, then tags, then alarms; Timescale reads in 10-minute chunks.
  - `points(asset_prefix: str, tags: list[str], start, end, limit: int = 10_000) -> list[TagPoint]` ascending; `modes(stacker: int, start, end) -> list[ModeEvent]` ascending.
  - `drop_raw_before(cutoff: datetime) -> None` — Timescale calls `SELECT twin.drop_raw_chunks(:cutoff)`; memory deletes points/alarms/modes older than `cutoff`.
- `ingest/derived.py` — `DerivedStore` Protocol (async), `IncidentNotFound`, `AlreadyDismissed`, `DeleteCounts(stops: int, incidents: int, anomalies: int)`:
  - `upsert_stop(stop: Stop) -> None` (key `(stacker, started_at)`), `upsert_anomaly(a: Anomaly) -> None` (key `(stacker, tag, detector, started_at)`)
  - `upsert_incident(inc: Incident) -> Incident` — key `id`; when the stored row is `dismissed`, status and `dismissed_*` are kept; a new row is written as given (a recompute may insert it dismissed). Returns the stored row.
  - `stops(stacker: int | None, start, end, include_short: bool, limit: int) -> list[Stop]` (started_at in window, newest first); `stops_for_incident(incident_id: UUID) -> list[Stop]` (oldest first)
  - `incidents(stacker: int | None, status: IncidentStatus | None, start, end, limit: int) -> list[Incident]` — overlap (`started_at < end and (ended_at is null or ended_at >= start)`), newest first; `get_incident(id) -> Incident | None`
  - `latest_incident(stacker: int, before: datetime) -> Incident | None` (newest with `started_at < before`); `dismissed(stacker: int, start, end) -> list[Incident]` (dismissed with `started_at` in window)
  - `anomalies(stacker: int | None, start, end, limit: int, tags: list[str] | None = None) -> list[Anomaly]` (overlap, newest first)
  - `latest_stop_start(stacker: int) -> datetime | None`
  - `dismiss(id: UUID, by_name: str, by_sub: str, reason: str, at: datetime) -> Incident` (raises `IncidentNotFound` / `AlreadyDismissed`; Timescale: one `UPDATE … WHERE id = :id AND status <> 'dismissed' RETURNING`)
  - `delete_derived(stacker: int, start, end) -> DeleteCounts` (`started_at` in `[start, end)`), `purge_before(cutoff: datetime) -> DeleteCounts`, `ping() -> bool`
- Migration `0004_incidents` (`revision="0004"`, `down_revision="0003"`, branch twin): `SELECT remove_retention_policy('twin.<t>', if_exists => true)` for the three hypertables; tables `twin.stops` (columns = `Stop` fields; PK `id`; `UNIQUE (stacker, started_at)`; index `(stacker, started_at DESC)`, index `(incident_id)`), `twin.incidents` (columns = `Incident` fields; `status` CHECK in the three values; `created_at`/`updated_at timestamptz NOT NULL DEFAULT now()`; index `(stacker, started_at DESC)`), `twin.anomalies` (columns = `Anomaly` fields; `UNIQUE (stacker, tag, detector, started_at)`; index `(stacker, started_at DESC)`); function `twin.drop_raw_chunks(older_than timestamptz) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public` that runs `drop_chunks('twin.<t>', older_than => older_than)` for the three hypertables, `REVOKE ALL … FROM PUBLIC`, `GRANT EXECUTE … TO twin_app` (inside `DO` guarded by `pg_roles`). Reason: `drop_chunks` needs the table owner, rca-detect runs as `twin_app`. Downgrade drops function and tables and re-adds the policies with `RETENTION_DAYS` (fallback 30).

- [ ] **Step 1: Write failing tests**

```python
# test_models.py
def test_incident_id_is_stable_across_timezones():
    a = incident_id(7, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    b = incident_id(7, datetime(2026, 11, 19, 13, 0, tzinfo=timezone(timedelta(hours=1))))
    assert a == b and a != stop_id(7, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
def test_bus_message_roundtrip_derived()  # IncidentEvent / AnomalyEvent / HeartbeatEvent through TypeAdapter(BusMessage)
# test_clock.py
def test_observed_flag(): c = SourceClock("replay"); assert not c.observed; c.observe(T0); assert c.observed
# test_store_contract.py (memory here, Timescale via the integration re-import)
async def test_iter_events_orders_by_time_and_filters_stackers(store)  # stacker 8 events absent, times ascending
async def test_points_and_modes_window(store)
async def test_drop_raw_before(store)  # point at BASE kept, point at BASE - 31 d gone after drop_raw_before(BASE - 30 d)
# test_derived_contract.py — fixture `derived` = InMemoryDerivedStore() (integration re-imports, like test_timescale_store)
async def test_upsert_stop_is_idempotent(derived)  # same (stacker, started_at) twice, ended later → one row, ended_at set
async def test_upsert_keeps_dismissal(derived):
    await derived.upsert_incident(inc(status="open"))
    await derived.dismiss(inc_id, "Ada Operator", "user-1", "test run", T0)
    stored = await derived.upsert_incident(inc(status="resolved", stop_count=2))
    assert stored.status == "dismissed" and stored.dismissed_by == "Ada Operator" and stored.stop_count == 2
async def test_dismiss_twice_raises(derived)  # AlreadyDismissed; unknown id → IncidentNotFound
async def test_incidents_overlap_window_and_status_filter(derived)  # open incident started before the window is listed
async def test_anomalies_filter_by_tags(derived)
async def test_delete_derived_only_window(derived)  # rows outside [start, end) and other stackers kept; counts returned
async def test_purge_before(derived)
async def test_latest_stop_start_and_latest_incident(derived)
```

Integration (`test_timescale_store.py`): `TABLES` adds `twin.stops, twin.incidents, twin.anomalies`; `test_migration_creates_hypertables_and_retention` now asserts the hypertables exist and **no** `policy_retention` job is left; new `test_twin_app_can_drop_old_chunks` (as `twin_app`, `SELECT twin.drop_raw_chunks(now() - interval '30 days')` succeeds). `test_derived_timescale.py` re-imports the derived contract with a `TimescaleDerivedStore` fixture.

- [ ] **Step 2: Run** unit → FAIL. **Step 3: Implement** models, clock flag, store methods, derived stores, migration, retention defaults. **Step 4: Run** `uv run pytest tests/unit -q` and `uv run pytest -m integration tests/integration/test_timescale_store.py tests/integration/test_derived_timescale.py tests/integration/test_schemas.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(rca): derived tables, stores and source-clock retention groundwork (30 days)`

### Task 3: StopDetector

**Files:**
- Modify: `src/rca/detect/state.py` (add `view`)
- Create: `src/rca/detect/stops.py`, `tests/unit/test_stops.py`

**Interfaces:**
- Consumes: `StateTracker`, `Stop`, `stop_id`, `derived_source`, `StackerTemplate.ignore_reason`, `stop_min_s`.
- Produces:
  - `StackerView` (frozen dataclass in `detect/state.py`): `stacker, status: StackerStatus, stale: bool, packml_state: int | None, packml_state_at: datetime | None, packml_mode: int | None, newest_counter_change: datetime | None, has_packml: bool, last_seen: datetime | None`; `StateTracker.view(stacker: int, now: datetime) -> StackerView`.
  - `StopChange(kind: Literal["started","updated","ended"], stop: Stop)` (frozen dataclass).
  - `StopDetector(template: StackerTemplate)` with `update(view: StackerView, now: datetime, source: DerivedSource) -> list[StopChange]`, `alarm(event: AlarmEvent) -> list[StopChange]`, and (final fix wave, P27-A5) `take_released() -> list[Stop]`. `open_stop` and `seed_open` as first planned were removed in the final fix wave (dead production API; tests derive the open stop from the emitted changes).
- Rules (Global Constraints): start when `packml_state ∈ stopped` (with PackML) or `now − newest_counter_change > counter_stall_s` (no PackML ever seen) — `started_at` per the constraint, never from staleness; end when `packml_state ∈ running` (`ended_at = packml_state_at`) or, fallback, `newest_counter_change > started_at` (`ended_at = newest_counter_change`); `duration_s`, `short = duration_s < stop_min_s`. `stale` while open → `data_gap = True` ("updated"). `manual` from `packml_mode in suspended_modes` at start or any later view. The detector keeps a per-stacker buffer of non-ignored `alarm`-class activations (last 120 s): `first_alarm` = text of the earliest in `[start − 120 s, start + 5 s]`; `alarm_count` counts `[start − 120 s, end]`. `packml_state`/`packml_mode` are the values at start.

- [ ] **Step 1: Write failing tests** (synthetic sequences through a real `StateTracker` + `SourceClock("replay")`)

```python
def test_real_restart_2_4_6_is_one_stop():  # 6@0, 2@10, 4@40, 6@55 → one stop 10→55, duration 45, not short
def test_twenty_second_blip_is_short():     # 6, 2@0, 6@20 → short True
def test_stop_while_manual():               # mode 3 then 2@0 → manual True, packml_mode 3; mode 3 set mid-stop also → manual
def test_stale_gap_during_stop_sets_data_gap_and_keeps_stop_open():
    # 2@0, clock to 400 s with no stacker-7 data → still open, data_gap True; 6@500 → ended_at = t(500)
def test_staleness_never_starts_a_stop()    # running, stale, back with 6 → no stop
def test_counter_fallback_times():          # no PackML; counter changes @0; tick @61 → started_at = t(60); counter @90 → ended_at = t(90)
def test_first_alarm_window_and_count():
    # alarm @-130 (outside), ignored "duplex detection not enabled" @-10, alarm 51176 @-5, warning @-3, alarm @+4, alarm @+30; stop 0→60
    assert stop.first_alarm == "alert 51176" and stop.alarm_count == 3
def test_stop_identity_is_stacker_and_start(): assert stop.id == stop_id(7, t(10))
```

- [ ] **Step 2–4:** fail → implement → `uv run pytest tests/unit/test_stops.py tests/unit/test_state.py -q` pass.
- [ ] **Step 5: Commit** `feat(rca): stop detector on the state tracker rules`

### Task 4: IncidentBuilder

**Files:**
- Create: `src/rca/detect/incidents.py`, `tests/unit/test_incidents.py`

**Interfaces:**
- Consumes: `StopChange`, `Stop`, `Incident`, `incident_id`, `stop_min_s`, `incident_merge_s`.
- Produces:
  - `incident_title(first_alarm: str | None, stacker: int) -> str` — cuts the text at the first `GVL_` or `DE:` (and a ` / ` right before it), strips whitespace and trailing `/`; `None` or empty → `f"Stop on stacker {stacker:02d}"`.
  - `BuilderResult(incidents: list[Incident], stops: list[Stop])` — incidents changed, stops whose `incident_id` was just set.
  - `IncidentBuilder(template: StackerTemplate)`: `on_stop(change: StopChange, now: datetime) -> BuilderResult`, `tick(now: datetime) -> BuilderResult`, `release(stop_id: UUID) -> None` (final fix wave: the builder forgets a group when the detector has released all its stops), `mark_dismissed(incident_id: UUID) -> None`, `seed(incident: Incident, stops: list[Stop]) -> None`, `seed_dismissed(incidents: list[Incident]) -> None`. `merge_candidate` was removed in the final fix wave.
- Rules: creation at `now − started_at ≥ stop_min_s` for an open stop (on `on_stop` and `tick`) or at an `ended` change with `duration_s ≥ stop_min_s`; id from the first stop; title from the first stop's `first_alarm` (re-derived while the first stop updates). On `started`: if the latest non-dismissed incident's `ended_at` is set and `stop.started_at − ended_at ≤ incident_merge_s` → join (stop gets `incident_id`, incident `ended_at=None`, `status="open"`, `stop_count+1`). `downtime_s = Σ ((ended_at or now) − started_at)`; while a stop runs, `tick` re-emits the incident when `now` passed the last emission by ≥ 30 s. `ended_at` = last stop's `ended_at`. `tick` resolves an open incident when `ended_at` is set and `now − ended_at ≥ incident_merge_s`. `manual` = any stop manual; `source` = first stop's. An id in `seed_dismissed` is emitted with that incident's `status`/`dismissed_*` when created.

- [ ] **Step 1: Write failing tests**

```python
def test_short_stop_never_creates_incident()
def test_incident_created_at_30s_while_running():  # started @0; tick @29 → none; tick @30 → one open incident, stop linked
def test_long_stop_seen_only_at_end_creates_incident()  # started @0, ended @40, no tick in between
def test_two_stops_90s_apart_merge():  # stop 0→40, stop 130→170 → one incident, stop_count 2, downtime 80
def test_stop_after_merge_window_opens_new_incident()   # 0→40, 161→201 → two incidents
def test_short_stop_before_incident_is_not_linked()     # 0→10 then 50→100 → incident has 1 stop, first stop incident_id None
def test_short_stop_after_incident_merges()
def test_resolves_after_merge_window():  # ended @40; tick @159 → open; tick @160 → resolved
def test_dismissed_incident_absorbs_nothing():  # mark_dismissed, stop @100 (within 120 s) → not joined; 40 s later → new incident
def test_incident_id_is_first_stop_identity(): assert inc.id == incident_id(7, t(0))
@pytest.mark.parametrize("text,title", [
    ("A/Robot system failure/GVL_G.Alm_Motor000", "A/Robot system failure"),
    ("Alarm/C stacking_camera not on / DE: Stacking - Kamera nicht on", "Alarm/C stacking_camera not on"),
    (None, "Stop on stacker 07")])
def test_incident_title(text, title): assert incident_title(text, 7) == title
```

- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): incident builder with merge, stable ids and dismissal rules`

### Task 5: Anomaly detectors

**Files:**
- Create: `src/rca/detect/anomaly.py`, `tests/unit/test_anomaly.py`

**Interfaces:**
- Consumes: `ZScoreParams`, `EwmaParams`, `ThresholdParams`, `AnomalyRule`, `StackerTemplate.is_process_tag/anomaly_rule/station_for_tag`, `Anomaly`, `anomaly_id`.
- Produces:
  - `Score(flagged: bool, score: float, direction: Literal["high","low"])`; `Detector` Protocol: `name: DetectorName`, `consecutive: int`, `observe(ts: datetime, value: float) -> Score | None` (None while warming up or undefined).
  - `RollingZScore(params)`: z against the window **before** adding the sample (population std); window = samples within `window_s` of `ts`; None below `min_samples` or when `max(std, min_std)` < 1e-9; then adds the sample.
  - `Ewma(params)`: mean starts at the first value, var 0; score = |x − mean| / sqrt(var) before updating; `diff = x − mean; mean += α·diff; var = (1 − α)(var + α·diff²)`; None below `min_samples` or when `max(sqrt(var), min_std)` < 1e-9. Level-shift detector: mean/var are not updated while the sample is flagged; after `rebaseline_s` (default 1800) of data time continuously flagged the sample is reported un-flagged (closing the anomaly there) and the detector re-seeds from its value (mean = value, var 0) and warms up again. Slow drift is a known gap.
  - `Threshold(params)`: flagged while outside `[min, max]`, score = distance to the violated limit, `consecutive = 1`.
  - `AnomalyEngine(template, stacker: int)`: `observe(point: TagPoint, running: bool, source: DerivedSource) -> list[Anomaly]` and `stop_running(at: datetime) -> list[Anomaly]`. Skips non-process tags, non-numeric/bool values and `quality == "bad"`; samples while not running are ignored (and close open anomalies via `stop_running`). An anomaly opens at the first of `consecutive` flagged samples (emitted once, `ended_at=None`), tracks `peak` (value at max score) and `score` (max), and closes at the first un-flagged sample (`ended_at` = that sample's time, emitted again).

- [ ] **Step 1: Write failing tests**

```python
def test_constant_signal_never_flags():  # 500 samples of 0.0 then 0.0 → no Score flagged, no exception, engine emits nothing
def test_zscore_needs_60_samples_and_3_consecutive():
    # 60 samples N(10, 0.1) (seeded), then 2 samples at 20 → nothing; 3rd → one Anomaly(detector="zscore", direction="high", started_at = first of the 3)
def test_zscore_window_forgets_old_samples()  # samples older than 30 min don't count toward min_samples
def test_ewma_flags_level_shift()   # 10σ step after warm-up stays flagged → Anomaly(detector="ewma"); a slow ramp is not detected
def test_anomaly_ends_at_first_sample_back_inside()
def test_threshold_rule():  # rule {tag_pattern: '^e_stacking_separator_tension$', threshold: {max: 5}} → flagged while > 5, score = value - 5
def test_engine_ignores_non_process_and_not_running()  # packml/counter tags and running=False → nothing
def test_stop_running_closes_open_anomaly()
```

- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): pluggable anomaly detectors (z-score, EWMA, threshold)`

### Task 6: DetectPipeline

**Files:**
- Create: `src/rca/detect/pipeline.py`, `tests/unit/test_pipeline.py`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces:
  - `DerivedChanges(stops: list[Stop], incidents: list[Incident], anomalies: list[Anomaly])` with `merge(other) -> DerivedChanges` and `empty -> bool`.
  - `DetectPipeline(template, clock: SourceClock, freshness_s: int, rca_scope: Scope, *, emit_from: dict[int, datetime] | None = None, emit_until: datetime | None = None)`:
    - `feed(event: BusEvent) -> DerivedChanges` — ignores stackers outside `rca_scope`; splits a `TagBatch` into its points sorted by timestamp and applies them one at a time (`tracker.apply(TagBatch(items=[p]))`, then `StopDetector.update(tracker.view(...), clock.now(), derived_source(p.source))`, `AnomalyEngine.observe(p, running=view.status == "running", …)`); on a stop `started` calls `AnomalyEngine.stop_running(stop.started_at)`; alarms go to the tracker and `StopDetector.alarm`; every stop change goes to `IncidentBuilder.on_stop`, then `IncidentBuilder.tick(clock.now())`.
    - `tick() -> DerivedChanges` — `tracker.tick()`, `StopDetector.update` for each RCA stacker, `IncidentBuilder.tick`.
    - Dedupe: a tag point whose timestamp ≤ the last one processed for its `(asset_path, tag)` is dropped; alarms and modes are dropped when their store key (alarm `(event_id, alert_number, state, timestamp)`, mode `(asset_path, timestamp, mode, state)`) was seen in the last 15 min of event time. `duplicates` counter.
    - Emit window: outputs with `started_at < emit_from[stacker]` or `≥ emit_until` are discarded (pre-roll only warms state).
    - `use_clock(clock: SourceClock) -> None` (catch-up runs on an event-driven `SourceClock("replay")`, live on the worker clock), `mark_dismissed`, `seed`, `seed_dismissed` (delegate to the builder). `merge_candidate` and `seed_open_stop` (which delegated to `StopDetector.seed_open`) were removed in the final fix wave.

- [ ] **Step 1: Write failing tests**

```python
def test_batch_with_stop_and_restart_records_one_stop():
    # one TagBatch with PackML 6@0, 2@10, 6@50 given out of order → one stop 10→50 and one incident
def test_duplicate_events_do_not_double_count():
    # feed the same alarm and PackML/tension batches twice → one stop, alarm_count 1, one anomaly, pipeline.duplicates > 0
def test_scripted_fault_gives_one_incident_with_alarm_and_anomaly():
    # 70 tension samples while running, drift x3, alarm 51176 @-5, PackML 2@0, tick, 6@45 → incidents == 1, first_alarm set, one anomaly ended before 0
def test_emit_from_discards_pre_roll_outputs()  # stop before emit_from not returned; later stop returned
def test_out_of_scope_stacker_is_ignored()      # stacker 8 PackML 2 → nothing
def test_tick_creates_incident_in_replay_clock()  # 2@0 then other-stacker data advancing clock to 31 s → incident open
```

- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat(rca): detection pipeline with ordering, dedupe and emit window`

### Task 7: rca-detect worker, recompute, lock, retention, compose and docs

**Files:**
- Create: `src/rca/core/lock.py`, `src/rca/workers/detect.py`, `tests/unit/test_detect_worker.py`, `tests/unit/test_lock.py`
- Modify: `src/rca/ingest/bus.py` (`bus_topic` for derived kinds: incident `twin/v1/{asset_path}/incident`, anomaly `twin/v1/{item.asset_path}/anomaly`, heartbeat `twin/v1/detect/heartbeat`; `send(events: Sequence[BusMessage])`; `bus_subscribe` yields `BusMessage`), `src/rca/workers/bus_consumer.py` (`_handle` skips non-raw kinds until Task 8), `tests/unit/test_bus.py`, `docker-compose.yml`, `services/rca-service/Makefile`, `scripts/dev-replay.ps1`, `services/rca-service/README.md`
- Test: `tests/unit/test_no_plant_writes.py` (unchanged, must pass)

**Interfaces:**
- `core/lock.py`: `DETECT_LOCK_KEY = 0x52434144`; `WriterLock(engine)` with `acquire() -> bool` (dedicated connection, `pg_try_advisory_lock`), `check() -> None` (`SELECT 1` on that connection; raises `LockLost`), `release() -> None`; `InMemoryWriterLock(held_elsewhere: bool = False)` for tests.
- `workers/detect.py`:
  - `async catch_up(pipeline, store, derived, stackers: list[int], now: datetime, write) -> int` — per stacker `emit_from = (derived.latest_stop_start(s) or store.latest_state_inputs(s).last_seen − 1 h) − 10 min` (skip a stacker with no data); seeds `latest_incident(s, before=emit_from)` with its stops, `seed_dismissed(derived.dismissed(s, emit_from − merge_s, now))`; runs `store.iter_events(stackers, min(emit_from) − 30 min, now + 1 µs)` through the pipeline on an event-driven clock and `write`s every change; returns events processed.
  - `DetectWorker(settings, template, store, derived, lock, publisher_factory, bus_source: Callable[[], AsyncIterator[BusMessage]], clock: SourceClock, *, tick_s=5.0, heartbeat_s=30.0, retention_s=3600.0, stats_interval_s=60.0, buffer_max=100_000)` with `run() -> None` and `stats -> dict`: lock (else raise `WriterLockBusy`), start the bus task first (raw kinds into a buffer, derived kinds ignored, drop-oldest past `buffer_max` counted), `catch_up`, `pipeline.use_clock(clock)`, then drain buffer + live; tasks: consumer, ticker (every 5 s; before ticking, `mark_dismissed` for `derived.dismissed(stacker, now − 1 day, now)`), heartbeat (`HeartbeatEvent(sent_at=datetime.now(UTC))`), retention, lock check (every 30 s), stats log (`detect_stats`). Writes: `upsert_stop`, `upsert_incident` (publish the **returned** row as `IncidentEvent`), `upsert_anomaly` (publish `AnomalyEvent`); write retried 3× (0.5, 1, 2 s) then counted `write_dropped`; bus failures counted, never retried. A dead task → log `detect_task_died`, raise `DetectTaskDied` (same pattern as `IngestWorker._task_done`).
  - `async run_retention(store, derived, clock, days: int) -> bool` — returns False and deletes nothing when `clock.mode == "replay" and not clock.observed`; else `cutoff = clock.now() − days` → `store.drop_raw_before(cutoff)`, `derived.purge_before(cutoff)`.
  - `async recompute(settings, template, store, derived, lock, stacker: int, start: datetime, end: datetime) -> RecomputeReport(stops: int, short: int, incidents: int, anomalies: int, dismissals_kept: int, dismissals_dropped: int)` — lock or `WriterLockBusy`; keep `dismissed(stacker, start, end)`; `delete_derived(stacker, start, end)`; seed as in catch-up; events `[start − 30 min, end)`, `emit_from={stacker: start}`, `emit_until=end`; no bus publishing.
  - CLI `python -m rca.workers.detect [run]` and `python -m rca.workers.detect recompute --stacker 7 --from <iso> --to <iso>`; on `WriterLockBusy` recompute prints `stop rca-detect first (docker compose stop rca-detect)` and exits 2; prints the report. `main()` sets the Windows selector loop.
- Compose `rca-detect`: `<<: *rca-service`, `command: ["python", "-m", "rca.workers.detect"]`, env files `services/rca-service/.env` + `infra/env/twin-app.env` only, `depends_on` migrate (completed) + mosquitto (healthy), `restart: unless-stopped`, no ports; header comment lists it. `make up` and `dev-replay.ps1` start it; `reset-twin` also truncates `twin.stops, twin.incidents, twin.anomalies` after stopping `rca-detect rca-api` (`$(COMPOSE) stop rca-detect rca-api` first, `$(COMPOSE) start rca-detect rca-api` afterwards); README: service list, recompute usage, retention now runs in rca-detect on the source clock (hourly, 30 days), `RETENTION_DAYS` belongs in `.env` (migrate only uses it for a downgrade), reset steps.

- [ ] **Step 1: Write failing tests** (fakes: `FakeBus` from conftest, `InMemoryStore`, `InMemoryDerivedStore`, `InMemoryWriterLock`, a recording publisher factory)

```python
async def test_worker_writes_and_publishes_incident()  # scripted fault on the fake bus → derived has 1 incident; publisher saw IncidentEvent with the stored row
async def test_catch_up_records_stop_that_happened_while_down()  # events only in the store → stop + incident written before live events
async def test_catch_up_is_idempotent()  # run catch_up twice → same row counts
async def test_retention_waits_for_source_clock():
    assert await run_retention(store, derived, SourceClock("replay"), 30) is False  # nothing deleted although data is 19 Nov
    clock.observe(T0); assert await run_retention(...) is True  # rows older than T0 - 30 d gone, T0 rows kept
async def test_recompute_keeps_dismissals_by_first_stop()  # dismissed incident recomputed → same id, still dismissed; dismissals_kept == 1
async def test_recompute_refuses_when_locked(capsys)  # InMemoryWriterLock(held_elsewhere=True) → exit 2, message exact
async def test_worker_exits_when_a_task_dies()  # derived.upsert_stop raises a non-retryable bug in the ticker → DetectTaskDied
async def test_heartbeat_published()  # heartbeat_s=0.01 → HeartbeatEvent seen
def test_bus_topic_for_derived_kinds()  # test_bus.py
```

- [ ] **Step 2–4:** fail → implement → `uv run pytest tests/unit -q` pass (incl. `test_no_plant_writes.py`).
- [ ] **Step 5: Stack check** `docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt rca-detect` → `docker compose logs rca-detect` shows `detect_started` and, within 60 s, `detect_stats`; `docker compose exec -T rca-detect python -m rca.workers.detect recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-19T01:00:00Z` prints the lock message and exits 2.
- [ ] **Step 6: Commit** `feat(rca): rca-detect worker with catch-up, recompute, advisory lock and source-clock retention`

### Task 8: rca-api forwards incidents and anomalies; detect_last_seen

**Files:**
- Modify: `src/rca/ingest/hub.py`, `src/rca/workers/bus_consumer.py`, `src/rca/api/app.py` (source type `BusMessage`), `src/rca/api/schemas.py`, `src/rca/api/routers/meta.py`, `openapi.json`
- Test: `tests/unit/test_bus_consumer.py`, `tests/unit/test_stream.py`, `tests/unit/test_api.py`, `tests/unit/test_openapi.py` (`STREAM_MODELS` += `IncidentMessage`, `AnomalyMessage`)

**Interfaces:**
- `IncidentMessage(type="incident", item: Incident)`, `AnomalyMessage(type="anomaly", item: Anomaly)` join `StreamMessage`; `StreamFilter.apply` passes them to every client.
- `BusConsumer(..., wall: Callable[[], datetime] = lambda: datetime.now(UTC))`: raw kinds as before; `IncidentEvent`/`AnomalyEvent` → broadcast the message; any derived kind (incl. heartbeat) sets `detect_last_seen` (wall clock). Property `detect_last_seen -> datetime | None`.
- `Meta.detect_last_seen: AwareDatetime | None` (wall clock; `null` until the first rca-detect message).

- [ ] **Step 1: Failing tests**

```python
async def test_incident_event_is_broadcast_and_marks_detect_seen()  # FakeBus IncidentEvent → hub client gets {"type":"incident"}, consumer.detect_last_seen == fake wall time
async def test_heartbeat_only_marks_detect_seen()  # no hub message, tracker untouched
async def test_meta_reports_detect_last_seen(running_client)  # null before, ISO after a heartbeat
async def test_stream_forwards_incident_without_assets_filter(ws_client)
```

- [ ] **Step 2–4:** fail → implement → pass. `uv run python -m rca.api.export_openapi` → `test_openapi.py` passes.
- [ ] **Step 5: Commit** `feat(rca): stream incidents and anomalies; report detection liveness`

### Task 9: REST for stops, incidents, anomalies, dismiss and the timeline

**Files:**
- Create: `src/rca/detect/timeline.py`, `src/rca/api/routers/stops.py`, `incidents.py`, `anomalies.py`, `tests/unit/test_timeline.py`, `tests/unit/test_api_incidents.py`, `tests/integration/test_detect_fault.py`
- Modify: `src/rca/api/app.py` (`create_app(..., derived: DerivedStore | None = None)`, default `TimescaleDerivedStore(engine)`), `src/rca/api/deps.py` (`Runtime.derived`), `src/rca/api/schemas.py`, `tests/conftest.py` (`derived` fixture passed to `build_app`), `openapi.json`, `tests/unit/test_openapi.py` (route set)

**Interfaces:**
- `TimelineItem(kind: Literal["packml","mode","alarm","anomaly","stop"], at, until: AwareDatetime | None = None, station: str, label: str, code: int | None = None, alert_type: Literal["alarm","warning","info"] | None = None, alarm_state: Literal["active","reset"] | None = None, tag: str | None = None, ignored: bool = False)`.
- `build_timeline(incident, stops, anomalies, packml_points: list[TagPoint], modes: list[ModeEvent], alarms: list[AlarmEvent], template, now: datetime, *, show_ignored: bool, show_info: bool) -> tuple[datetime, datetime, list[TimelineItem]]` — window per constraint; PackML items only on value change (`until` = next change or window end, station `"M"`, `code` = state); modes station from the asset path's last segment, else `"M"`; alarms with `ignored` from `template.ignore_reason` (dropped unless `show_ignored`; `info` dropped unless `show_info`); anomalies station `template.station_for_tag(tag)`; stops station `"M"`; sorted by `at`.
- Schemas: `IncidentDetail(incident: Incident, stops: list[Stop], anomalies: list[Anomaly], timeline: list[TimelineItem], window_start, window_end)`, `DismissRequest(reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)])`.
- Routes (all need a principal):
  - `GET /v1/stops?stacker=&hours=24&include_short=false&limit=200` (`hours` 1–720, `limit` ≤ 1000) → `list[Stop]`
  - `GET /v1/incidents?stacker=&status=&hours=168&limit=100` (`hours` 1–720, `limit` ≤ 500) → `list[Incident]`
  - `GET /v1/incidents/{id}?show_ignored=false&show_info=false` → `IncidentDetail`; 404 unknown; the window's `now` is the source clock; data from `stops_for_incident`, `derived.anomalies(stacker, window)`, `store.points(stacker_path, [state_tag], window)`, `store.modes`, `store.alarms(stacker, window, None, 5000)`.
  - `POST /v1/incidents/{id}/dismiss` body `DismissRequest` → `Incident` (`principal.name`, `principal.sub`, `at = datetime.now(UTC)`); 404 / 409; on success broadcasts `IncidentMessage`.
  - `GET /v1/anomalies?stacker=&hours=24&start=&end=&limit=200` → `list[Anomaly]`; `start`/`end` (ISO, both or neither, `end − start ≤ 30 days`) override `hours` (the trends fixed window needs old windows).

- [ ] **Step 1: Failing tests**

```python
def test_timeline_window_and_hidden_items():  # ignored + info alarms absent by default, present with flags; window = [start-10min, end+2min]
def test_timeline_packml_transitions_only()   # 6,6,2,2,6 points → 3 packml items
async def test_incident_detail_404(client, auth)
async def test_dismiss_stores_who_and_409_on_repeat(client, auth, derived)  # dismissed_by == "Ada Operator", dismissed_by_sub == "user-1"; second → 409
async def test_dismiss_rejects_blank_reason(client, auth)  # "   " → 422; 501 chars → 422
async def test_stops_hide_short_by_default(client, auth, derived)
async def test_incidents_window_uses_source_clock(running_client, replay_settings, auth, derived)  # 19 Nov incident listed with hours=168
async def test_anomalies_fixed_window(client, auth, derived)  # start/end 10 days back returns it; only start → 422
```
Integration `test_detect_fault.py` (Timescale + Mosquitto, replay mode): run `IngestWorker`-free — publish the scripted fault (PackML 6 → 2, alarm 51176, tension drift, PackML 6 after 45 s) with `BusPublisher`, write the same events to the `TimescaleStore`, run `DetectWorker` for ≤ 10 s, then `GET /v1/incidents` → exactly one incident; its detail timeline has an `alarm` item with `code == 51176` and an `anomaly` item on `e_stacking_separator_tension`.

- [ ] **Step 2–4:** fail → implement → pass (unit + `uv run pytest -m integration tests/integration/test_detect_fault.py -q`). Export `openapi.json`.
- [ ] **Step 5: Commit** `feat(rca): stops, incidents, anomalies and dismiss endpoints with timeline`

### Task 10: Alarm journal API and ignored alarms out of the overview cards

**Files:**
- Modify: `src/rca/ingest/store.py` (protocol), `memory.py`, `timescale.py`, `src/rca/api/routers/alarms.py`, `src/rca/api/schemas.py`, `openapi.json`
- Test: `tests/unit/test_store_contract.py`, `tests/unit/test_api_alarms.py`

**Interfaces:**
- Store (keyword-only additions, defaults keep Phase 1 behaviour): `alarms(stacker, start, end, alert_type, limit, *, station: str | None = None, text: str | None = None, exclude: IgnoreSpec | None = None)`; `alarm_counts_per_stacker(start, end, *, exclude: IgnoreSpec | None = None)`; `top_alarms(stacker, start, end, limit, buckets, *, exclude: IgnoreSpec | None = None)`. `text` = case-insensitive *contains*, matched literally (Timescale: `position(lower(:q) in lower(text)) > 0`, no LIKE wildcards). `exclude` drops `alert_number = ANY(numbers)` or `text ~* ANY(patterns)` (memory: `re.search(p, text, re.I)`).
- `JournalAlarm(AlarmEvent)` + `ignored: bool`, `ignore_reason: str | None`.
- `GET /v1/alarms?stacker=&hours=24&type=&station=&q=&include_ignored=true&before=<iso>&limit=200` → `list[JournalAlarm]`, newest first; window `[window_end − hours, before or window_end)`; when a page is full, rows sharing the last row's timestamp are appended so `before=<last timestamp>` loses none.
- `/alarms/top` and `/alarms/per-stacker` pass `exclude=runtime.template.ignore_spec`.

- [ ] **Step 1: Failing tests**

```python
async def test_alarms_exclude_patterns_and_numbers(store)  # contract: memory + Timescale agree on the four drafts
async def test_alarms_text_is_literal(store)  # q="50%" matches "level 50% low" only; q="a_b" doesn't match "axb"
async def test_journal_marks_ignored(client, auth, store)  # ignored True + reason; include_ignored=false drops it
async def test_journal_cursor_keeps_ties(client, auth, store)  # 5 alarms at one timestamp, limit=3 → page has 5; before=<ts> → older rows only
async def test_top_alarms_exclude_ignored(client, auth, store)  # 10× "duplex detection not enabled" + 1× 51176 → top list == [51176]
async def test_per_stacker_excludes_ignored(client, auth, store)
```

- [ ] **Step 2–4:** fail → implement → pass (unit; integration `test_timescale_store.py` reruns the contract). Export `openapi.json`.
- [ ] **Step 5: Commit** `feat(rca): alarm journal filters and ignore list in alarm cards`

### Task 11: BFF, typed client, generated types, stream and incident helpers

**Files:**
- Modify: `lib/rca/proxy-path.ts` (+test), `app/api/rca/[...path]/route.ts`, `lib/rca/client.ts`, `lib/rca/api-types.ts` (`npm run rca:types`), `lib/rca/stream.ts` (+test)
- Create: `lib/rca/incidents.ts`, `lib/rca/incidents.test.ts`

**Interfaces:**
- `proxy-path.ts`: allowlist adds `stops`, `incidents`, `anomalies`; `parseDismissPath(segments: string[]): string | null` (exactly `["incidents", <lower/upper-case UUID>, "dismiss"]`); `DISMISS_BODY_MAX_BYTES = 2048`; `checkDismissBody(contentType: string | null, body: string): { ok: true; json: unknown } | { ok: false; status: 400 | 413 | 415 }` (415 unless `application/json`; 413 when UTF-8 length > 2048; 400 when not a JSON object).
- `route.ts`: `POST` = session (401) → `parseDismissPath` (404) → reject `Content-Length` > 2048 with 413 before reading → `checkDismissBody` → forward `POST` with `Content-Type: application/json` and the token; `PUT/PATCH/DELETE` stay 405 (`Allow: GET, POST`).
- `client.ts`: `getStops(user, params)`, `getIncidents(user, params)`, `getIncident(user, id, params)`, `getAnomalies(user, params)` typed from `paths`.
- `incidents.ts` (client-safe): types `Incident`, `Stop`, `Anomaly`, `IncidentDetail`, `TimelineItem`, `JournalAlarm`, `IncidentStatus`; `INCIDENT_STATUS_META: Record<IncidentStatus, { label: "Open" | "Resolved" | "Dismissed"; icon: … }>`; `formatDuration(seconds: number): string` ("45 s", "4 min", "1 h 05 min"); `bannerIncidents(list: Incident[]): Incident[]` (`ended_at === null && status !== "dismissed"`, newest first); `upsertIncident(list: Incident[], item: Incident, limit?: number): Incident[]` (replace by id, sort by `started_at` desc); `sourceNowMs(serverNowIso: string, states: Iterable<{ last_seen: string | null }>): number` (max of both); `isDetectionPaused(lastSeenIso: string | null, nowMs: number): boolean` (null or > 300 000 ms → true); `isUuid(value: string): boolean`.
- `stream.ts`: `KNOWN_TYPES` adds `incident`, `anomaly`; both need `item` to be a record with a string `id`.

- [ ] **Step 1: Failing tests**

```ts
test("dismiss path accepts only incidents/<uuid>/dismiss", () => {
  assert.equal(parseDismissPath(["incidents", "0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d", "dismiss"]), "incidents/0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d/dismiss");
  assert.equal(parseDismissPath(["incidents", "x", "dismiss"]), null);
  assert.equal(parseDismissPath(["alarms", "0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d", "dismiss"]), null);
});
test("dismiss body limits", () => {
  assert.deepEqual(checkDismissBody("text/plain", "{}"), { ok: false, status: 415 });
  assert.deepEqual(checkDismissBody("application/json", JSON.stringify({ reason: "ä".repeat(1100) })), { ok: false, status: 413 });
  assert.deepEqual(checkDismissBody("application/json; charset=utf-8", "[1]"), { ok: false, status: 400 });
});
test("incident and anomaly frames parse; missing id is rejected")
test("bannerIncidents keeps running, non-dismissed incidents")
test("formatDuration", () => { assert.equal(formatDuration(45), "45 s"); assert.equal(formatDuration(240), "4 min"); assert.equal(formatDuration(3900), "1 h 05 min"); });
test("isDetectionPaused", () => { assert.equal(isDetectionPaused(null, 0), true); assert.equal(isDetectionPaused(new Date(0).toISOString(), 300_001), true); });
```

- [ ] **Step 2:** `npm test` → FAIL. **Step 3:** Implement; `npm run rca:types`. **Step 4:** `npm test`, `npx tsc --noEmit`, `npm run build` → pass. `curl.exe -X PUT http://127.0.0.1:3000/api/rca/incidents` → 405 (dev server).
- [ ] **Step 5: Commit** `feat(plant): BFF dismiss route, incident client and stream types`

### Task 12: Priority-stop banner, detection notice, sidebar, recent incidents

**Files:**
- Create: `components/plant/priority-stop-banner.tsx` (client), `components/plant/detection-notice.tsx` (client), `components/plant/recent-incidents.tsx` (server), `components/plant/incident-status-badge.tsx`
- Modify: `app/dashboard/(workspace)/plant/page.tsx`, `app/dashboard/(workspace)/plant/stackers/[stacker]/page.tsx`, `components/dashboard/app-sidebar.tsx`, `lib/rca/copy.ts` (sections `banner`, `detection`, `incidents` basics)

**Behaviour:**
- Overview also fetches `getIncidents(user, { status: "open", hours: 720, limit: 20 })`; failure does **not** hide the page: render `<DetectionNotice>` with the copy "Couldn't load incidents." instead of a banner. *(Overruled by the final fix wave, P29-C1: the banner is always mounted with `initial=[]`, and the notice shows only until the first stream re-read works, so a failed first read heals.)*
- `<PriorityStopBanner initial pilotPaths serverNow>`: `bannerIncidents` from the initial list, updated by `useRcaStream().subscribe` (`incident` → `upsertIncident`); one `Alert` (destructive tokens) per running incident: "PRIORITY STOP", "Stacker 07 stopped · {formatDuration(sourceNow − started_at)} · Manual" (mode only when `manual`), title, a `Link` "Investigate →" to `/dashboard/plant/incidents/<id>`; duration re-rendered every 5 s.
- `<DetectionNotice initialMeta>`: `usePolledJson("/api/rca/meta", initialMeta)`; `isDetectionPaused(meta.detect_last_seen, Date.now())` → `Alert` "Detection paused — stops and incidents aren't being recorded. Check that rca-detect is running." (copy module). Shown on overview, incident list and detail.
- Sidebar Plant group order: Overview (`Factory`), Incidents (`Siren`, active on `/dashboard/plant/incidents*`), Alarm journal (`ScrollText`, active on `/dashboard/plant/alarms*`), Live trends (`Activity`); same `NAV_ITEM_CLASS`, `setOpenMobile(false)`.
- Stacker page: `<RecentIncidents>` = `getIncidents(user, { stacker, hours: 720, limit: 5 })` as a `Card` list (status badge, started UTC via `formatUtcTime`, downtime, title, link); failure → inline "Couldn't load incidents."; empty → "No incidents in the last 30 days."

- [ ] **Step 1:** Implement. **Step 2:** `npm test`, `npx tsc --noEmit`, `npm run build` → pass. **Step 3:** Page verification: during a replayed stop `/dashboard/plant` contains `PRIORITY STOP` and `Investigate`; with `docker compose stop rca-detect` and 5+ min wait it contains `Detection paused`; `/dashboard/plant/stackers/7` contains `Recent incidents`. Human checks: banner appears/disappears live, sidebar active states, 390 px, dark mode.
- [ ] **Step 4: Commit** `feat(plant): priority-stop banner, detection notice and recent incidents`

### Task 13: Incidents list page

**Files:**
- Create: `app/dashboard/(workspace)/plant/incidents/page.tsx`, `components/plant/incident-table.tsx` (client)
- Modify: `lib/rca/copy.ts` (`incidents` list copy)

**Behaviour:**
- `searchParams: Promise<{ status?: string; stacker?: string; hours?: string }>`; invalid values fall back (status any, hours 168, stacker = pilot). Header like the other plant pages (eyebrow, title "Incidents", `SourceBadge`, `ReadonlyBadge`), `<DetectionNotice>`, status filter as links (All / Open / Resolved / Dismissed) and range links (24 h / 7 d / 30 d) that keep the URL.
- `<IncidentTable initial>` (`components/ui/table`): Status (`IncidentStatusBadge`, icon + text), Stacker (`07`), Started (UTC), Downtime (`formatDuration`), Stops, First alarm (title, truncated with full text in `title`), Mode (`Manual` or `—`), a `Replay` badge when `source === "replay"`; each row links to the detail page (keyboard reachable); live `incident` messages `upsertIncident` (only when they match the filter). Empty → "No incidents in this period."; rca-api down → `<PlantUnavailable retryHref="/dashboard/plant/incidents" />`.

- [ ] **Step 1:** Implement. **Step 2:** `npm test`, `npx tsc --noEmit`, `npm run build`. **Step 3:** Page verification: `/dashboard/plant/incidents?hours=720` contains `Incidents`, `Downtime`, `Replay`; `?status=bogus` renders (200). Human checks: live row update, row focus/Enter, 390 px horizontal scroll.
- [ ] **Step 4: Commit** `feat(plant): incident list`

### Task 14: Incident detail page, timeline and dismiss dialog

**Files:**
- Create: `app/dashboard/(workspace)/plant/incidents/[id]/page.tsx`, `components/plant/incident-timeline.tsx`, `components/plant/incident-live-refresh.tsx` (client), `components/plant/dismiss-incident-dialog.tsx` (client), `lib/rca/timeline.ts`, `lib/rca/timeline.test.ts`
- Modify: `lib/rca/copy.ts` (`incident` detail copy), `lib/rca/trends.ts` (`trendsQuery` accepts `from`/`to`)

**Interfaces:**
- `lib/rca/timeline.ts`: `STATION_ORDER = ["M", "A", "K", "C", "D", "E", "G"]`; `layoutTimeline(items: TimelineItem[], windowStart: string, windowEnd: string): { rows: { station: string; packml: Band[]; marks: Mark[]; spans: Span[] }[]; ticks: { x: number; label: string }[] }` — `x` as a fraction 0..1, clamped; PackML bands only on row `M`; rows in `STATION_ORDER`, unknown stations last; ticks every 2 min (≤ 30 min window), 5 or 10 min otherwise, labels `HH:MM` UTC.
- Page: `params: Promise<{ id: string }>`, `searchParams: Promise<{ show_ignored?: string; show_info?: string }>`; `isUuid` else `notFound()`; `getIncident` 404 → `notFound()`, other failure → `PlantUnavailable`.
- Header: status badge, downtime, started/ended (UTC), `Manual` when manual, `SourceBadge`-style `Replay` badge for replay incidents, `<DismissIncidentDialog>` button unless dismissed; when dismissed: "Dismissed by {name} at {time}: {reason}".
- `<IncidentTimeline>` (server, SVG): rows per station, PackML band colours via status tokens (6 running, stopped set, others suspended), alarm ▲ (ignored ones muted), mode ◆, anomaly ▭ spans, stop ■ spans; each element has `<title>`; below it an accessible list (`<details>`) of all items in time order. Toggle links "Show ignored alarms" / "Show info messages" set the URL params.
- Stops table; anomalies list linking to `/dashboard/plant/trends?` + `trendsQuery({ asset: stackerPath(stacker), keys: [selectionKey(a.asset_path, a.tag)], from: window_start, to: window_end })`.
- `<IncidentLiveRefresh id>`: on an `incident` message with the same id → `router.refresh()` at most every 5 s.
- `<DismissIncidentDialog id>`: shadcn `Dialog` + `Textarea` (required, trimmed 1–500 chars, counter), POST `/api/rca/incidents/<id>/dismiss` JSON `{ reason }`; 200 → close + `router.refresh()`; 409 → "Someone already dismissed this incident." + refresh; other errors → inline message, dialog stays open.

- [ ] **Step 1: Failing tests** `lib/rca/timeline.test.ts`: a mark at the window start has `x === 0`, at the end `x === 1`, outside is clamped; rows follow `STATION_ORDER`; PackML items become bands on `M` only; tick spacing for a 14-min and a 60-min window. `trends.test.ts`: `trendsQuery` with `from`/`to` keeps them.
- [ ] **Step 2:** `npm test` → FAIL. **Step 3:** Implement. **Step 4:** `npm test`, `npx tsc --noEmit`, `npm run build` → pass.
- [ ] **Step 5:** Page verification: an incident id from `/v1/incidents` → page contains `Timeline`, `Stops`, `Dismiss`; `?show_ignored=1` contains an ignored alarm label when one is in the window; a random UUID → 404; `not-a-uuid` → 404. Dismiss through the BFF with curl (`-X POST -H "Content-Type: application/json" -d '{"reason":"test"}'`) → 200, again → 409; then the page shows "Dismissed by". Human checks: tooltips, dialog keyboard/focus trap, live refresh, dark mode.
- [ ] **Step 6: Commit** `feat(plant): incident detail with timeline and dismiss`

### Task 15: Alarm journal page

**Files:**
- Create: `app/dashboard/(workspace)/plant/alarms/page.tsx`, `components/plant/alarm-journal.tsx` (client), `lib/rca/journal.ts`, `lib/rca/journal.test.ts`
- Modify: `lib/rca/copy.ts` (`journal`)

**Interfaces:**
- `JournalQuery = { scope: "pilot" | "all"; station?: string; type?: "alarm" | "warning" | "info"; q?: string; showIgnored: boolean; hours: 24 | 168 }`; `parseJournalParams(params: Record<string, string | string[] | undefined>): JournalQuery` (unknown values → defaults: pilot, all stations/types, ignored shown, 24 h; `q` trimmed, ≤ 100 chars); `journalApiQuery(query: JournalQuery, pilot: number | undefined, before?: string): string` (`stacker` only for pilot, `include_ignored`, `limit=200`); `alarmKey(a: JournalAlarm): string` (`event_id|alert_number|state|timestamp`); `mergeAlarmPages(existing: JournalAlarm[], next: JournalAlarm[]): JournalAlarm[]` (dedupe by key, newest first).
- Page: filters in a GET `<form>` (stacker pilot/all `NativeSelect`, station, type, text `Input`, "Show ignored" `Checkbox`), server-rendered first page via `getAlarms`; `<AlarmJournal initial query>` renders a table (time UTC, stacker, station, number, type, state, text, "Ignored" badge with the reason in `title`) and "Load older" fetching `/api/rca/alarms?{journalApiQuery(query, pilot, last.timestamp)}`; a short page hides the button; errors show inline with retry.

- [ ] **Step 1: Failing tests** `journal.test.ts`: defaults; `scope=all` drops `stacker`; `ignored=0` gives `include_ignored=false`; `mergeAlarmPages` drops the tie rows repeated by the server; `q` over 100 chars is cut.
- [ ] **Step 2–4:** fail → implement → `npm test`, `npx tsc --noEmit`, `npm run build` pass.
- [ ] **Step 5:** Page verification: `/dashboard/plant/alarms` contains `Alarm journal` and `Ignored`; `?ignored=0` HTML doesn't contain `duplex detection not enabled`; `?q=%25` renders. Human checks: Load older appends without duplicates, form keyboard use, 390 px.
- [ ] **Step 6: Commit** `feat(plant): alarm journal`

### Task 16: Trends — anomaly bands and the fixed incident window

**Files:**
- Modify: `app/dashboard/(workspace)/plant/trends/page.tsx`, `components/plant/trends-view.tsx`, `lib/rca/trends.ts` (+test), `lib/rca/copy.ts`

**Interfaces:**
- `parseFixedWindow(from: string | undefined, to: string | undefined): { start: string; end: string } | null` (both valid ISO, `from < to`, span ≤ 7 days, else null); `anomalyBandsFor(anomalies: Anomaly[], keys: string[], startMs: number, endMs: number): AnomalyBand[]` (only selected `asset_path|tag` keys, open ones end at `endMs`, clamped to the window, `key` set).
- Page: `searchParams` gains `from`, `to`; a fixed window replaces `windowBounds` for the series and the anomaly request (`getAnomalies(user, { stacker: pilot, start, end, limit: 500 })`, else `hours` covering the range); passes `fixedWindow` and `initialAnomalies` to `TrendsView`. Anomaly fetch failure → chart without bands plus a note, never `PlantUnavailable`.
- `TrendsView`: with `fixedWindow` live points are off, range buttons replaced by "Fixed window {start}–{end} UTC" and a "Back to live" link (same asset/tags, no from/to); without it, bands are re-fetched via the BFF when range/selection change. `<TrendChart anomalyBands={…}>` gets real bands.

- [ ] **Step 1: Failing tests** in `trends.test.ts` for `parseFixedWindow` (reversed, > 7 days, garbage → null) and `anomalyBandsFor` (unselected tag dropped, open anomaly clamped).
- [ ] **Step 2–4:** fail → implement → `npm test`, `npx tsc --noEmit`, `npm run build` pass.
- [ ] **Step 5:** Page verification: the anomaly link from an incident detail page → HTML contains `Fixed window` and `Back to live`. Human checks: bands drawn on the right series, no live movement in fixed mode, Brush still works.
- [ ] **Step 6: Commit** `feat(plant): anomaly bands and fixed incident windows on trends`

### Task 17: Acceptance on the 19 Nov replay, report and docs

**Files:**
- Create: `docs/rca/phase-2-report.md`
- Modify: `CLAUDE.md` (file map: rca-detect, detect/*, derived stores, new routers, new pages/components/lib files, migration 0004, env/retention; Progress Log line), `README.md` (Plant section: incidents, journal, rca-detect), `docs/rca/PLAN.md` (Phase 2 status line), `services/rca-service/README.md` (anything the run showed missing)

- [ ] **Step 1:** `uv run ruff check src tests`, `uv run pytest -q`, `uv run pytest -m integration -q` (test containers) → all pass; `npm test`, `npx tsc --noEmit`, `npm run build` → pass. Record counts.
- [ ] **Step 2: Replay.** `make reset-twin` (Windows: the README steps: `docker compose stop rca-detect rca-api`, TRUNCATE, `docker compose start rca-detect rca-api`), then `scripts\dev-replay.ps1 -Speed 10` with `TWIN_SOURCE_MODE=replay` and the default template; wait for the replay container to exit (whole day).
- [ ] **Step 3: Counts.** `docker compose exec -T db psql -U postgres -d blyzk -c "SELECT count(*) AS stops, count(*) FILTER (WHERE NOT short) AS long_stops, count(*) FILTER (WHERE data_gap) AS gaps FROM twin.stops WHERE stacker = 7"` → stops 51 ± 2, long_stops 32 ± 2; `SELECT count(*), count(*) FILTER (WHERE status = 'open') FROM twin.incidents WHERE stacker = 7` → ≤ 32; anomaly counts per detector and top tags recorded. A larger difference is explained in the report (timestamp rule, de-duplication).
- [ ] **Step 4: Identity.** `docker compose stop rca-detect`; `docker compose run --rm rca-detect python -m rca.workers.detect recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`; the same counts and the same incident ids (`SELECT id FROM twin.incidents ORDER BY started_at` before/after) → identical; `docker compose start rca-detect`.
- [ ] **Step 5: Checks.** `/v1/alarms/top?stacker=7&hours=168` (dev token) has no "duplex detection not enabled"; three incident timelines inspected for ignored alarms (none shown by default); `/v1/meta.detect_last_seen` recent; stop rca-detect 6 min → overview shows "Detection paused". Page verification of every Phase 2 page; list the human browser checks from Tasks 12–16 in the report.
- [ ] **Step 6: Report** `docs/rca/phase-2-report.md`: what changed, how to run, test counts, acceptance numbers (stops/long stops/incidents/anomalies), recompute identity result, open decisions (ignore-list review, anomaly defaults, `alarm_count` definition), limitations (headless page checks only; dismiss without roles until Phase 5; ≤ 5 s dismissal race window in rca-detect).
- [ ] **Step 7: Commit** `docs(rca): phase 2 complete`

### Task 18: Live/recompute parity and alarm timing (added after Task 17)

The Task 17 acceptance run showed the live rca-detect and `recompute` disagreeing (one incident id, two anomaly ids, `alarm_count` on 6 stops, `packml_mode` at the start of 10 stops). Task 18 fixed the causes and settled two open decisions (see design §4.1 "Alarm timing", §4.2, §4.5):

- time-driven decisions of a stacker (incidents, staleness) use the stacker's own clock: its newest tag-point time plus the shared clock's elapsed time since it arrived, less a 30-s jitter allowance, steps capped at 30 s, so another stacker's PLC offset never enters; one tie order for points with the same timestamp (`StateTags.point_key`: PackML mode, state, counters, process values) in the pipeline and in the stores' `iter_events`;
- alarms keep their own timestamp when at most 20 min older than the gateway time (`ALARM_LATE_MAX_S`, `trusted_alarm_time`); late alarms attach to every stop by timestamp for 27 min (`LATE_ALARM_WINDOW` = 20 min + 300 s skew + 120 s lookback) and revise the stop and its incident, also a resolved one; `alarm_count` counts distinct `(alert_number, time)` activations of an active alarm; a catch-up replays from 120 min before its first emitted item (`PRE_ROLL`, 2 h);
- `test_live_and_recompute_produce_the_same_rows` compares every row of both paths; Task 17's acceptance steps 2–4 were run again (numbers in `phase-2-report.md`).
