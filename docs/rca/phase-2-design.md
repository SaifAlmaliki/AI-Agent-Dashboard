# Phase 2 — Stops, anomalies, incidents, alarm journal

Date: 2026-12-07 · Status: approved 2026-12-07 (with 30-day retention) · Parent spec: `docs/rca/PLAN.md` (Phase 2 row) · Builds on Phase 1 (`docs/rca/phase-1-report.md`)

Sequencing (decided 2026-12-07): Phase 2 runs **before** the "Data access moves to FastAPI" plan. Phase 2 touches only
rca-service, its `twin` tables and API-driven pages, so the order costs nothing. The data-access plan must land **before
Phase 5** (roles, approvals and audit build on the `users` table); order: Phase 2 → data access → Phases 3–5. The plan now
exists (`docs/superpowers/plans/2026-12-08-fastapi-data-access.md`, design in `docs/superpowers/specs/2026-12-08-fastapi-data-access-design.md`);
it also moves the plant API to the one camelCase naming style, so the snake_case field names in this document are the
Phase 2 contract.

## 1. Intent

Downtime is the problem; the 50% target is reached by finding causes faster. Phase 2 gives every real stop on the pilot
stacker (7) a record: when it started and ended, how long the line was down, and everything that happened around it on one
time axis — alarms, mode changes, PackML transitions and unusual process values. That record (an **incident**) is what
Phase 4's RCA will analyse and Phase 5's approvals will attach actions to. Operators and engineers see open stops at once
(banner on the overview), browse past ones, and can dismiss a stop that wasn't real.

## 2. Goals, non-goals, anti-goals

Goals
- A stop log for every stacker in the RCA scope, from PackML (counter-stall fallback), replay and live alike.
- Incidents for real stops (≥ 30 s), merged when the machine restarts and stops again quickly.
- Anomaly detection on stacker-7 process values (rolling z-score, EWMA, threshold rules), pluggable per tag.
- An alarm ignore list per stacker type for known noise.
- Pages: incident list, incident detail with timeline, alarm journal; priority-stop banner on the overview; recent
  incidents on the stacker page; live updates over the existing WebSocket.

Non-goals (later phases)
- Root-cause ranking, causal graph, 8D/Ishikawa report (Phase 4). Documents/RAG (Phase 3). Actions, approvals, roles,
  audit trail (Phase 5). Management/downtime reports.
- Moving Next.js data access to FastAPI (separate plan; Phase 2 touches no Next.js tables).

Anti-goals
- An incident flood: one incident per alarm, or per 5-second blip.
- Replayed incidents that look like live ones.
- A detector that silently stops and leaves the banner saying "all good".
- Noise alarms ("duplex detection not enabled", 538 a day on stacker 7) drowning the timeline.

## 3. Decisions taken in conversation (2026-12-07)

- **PackML mapping (option A):** PackML Stopped (2, 7, 8, 9, 10, 11) is a stop and counts as downtime whatever the mode.
  The mode ("Manual", "Maintenance") is shown next to it. `suspended_modes` now only turns *Execute* into "suspended"
  (machine moving under manual control — not a stop). This changes Phase 1's tracker rule and its tests.
- **Detection runs in its own worker, `rca-detect` (approach A).** Alternatives considered: inside rca-api (simplest, but
  ties detection to the web API, restarts interrupt it, two API copies would open duplicate incidents); inside the ingest
  worker (earliest, but mixes storing with judging, and a detector bug could stall ingest). rca-detect is the single writer
  of stops, anomalies and incidents; rca-api stays read-and-stream.
- Incidents open only on real stops; alarms and anomalies are evidence on the stop's incident (my proposal, accepted).
- An alarm ignore list per stacker type, reviewed by the PowerCo engineer (my proposal, accepted).

## 4. Behaviour

### 4.1 Stops
- Computed per stacker from the same `StateTracker` rules as the overview, so a tile and the stop log can't disagree.
- A stop **starts** when the status becomes `stopped` and **ends** at the next PackML **Execute (6), in any mode** —
  the same rule as the CSV analysis behind §8. (An Execute-in-Manual stretch still shows "suspended" on the tile, but it
  ends the stop: the machine is moving again.) Without PackML, the counter fallback ends it when a counter advances.
  Suspended or unconfirmed periods in between stay inside the stop (PackML restarts go Stopped → Idle → Execute). If
  data goes stale during a stop, the stop stays open and gets `data_gap = true`.
- **Times come from the data, not from when the worker noticed:** `started_at` = timestamp of the PackML point that
  entered the stopped state (fallback: the last counter change + `counter_stall_s`); `ended_at` = timestamp of the
  Execute point (fallback: the counter point that advanced). Live processing and `recompute` therefore produce identical
  values, which the identity below depends on. Staleness never starts or ends a stop.
- Fields: `id`, `stacker`, `started_at`, `ended_at?`, `duration_s?`, `packml_state` and `packml_mode` at start, `manual`
  (mode 2 or 3 at start or at any time during the stop), `first_alarm` (the first non-ignored `alarm`-class activation from
  120 s before the start to 5 s after), `alarm_count` (non-ignored **distinct** activations in the same window up to the
  end; see "Alarm timing" below), `short` (duration < `stop_min_s`, default 30 s), `data_gap`, `source`
  (`live`|`replay`), `incident_id?`.
- Identity is `(stacker, started_at)` — re-processing the same data never duplicates a stop.
- **Same instant, one order.** Several tag points can carry the same timestamp (a PackML Execute and a process sample
  in one message, or a mode change with the state change it comes with). They are fed in one order on every path: PackML
  mode, PackML state, counters, process values, then asset path and tag (`StateTags.point_key`, used by the live pipeline
  within a message and by the stores' `iter_events` for recompute and catch-up). So a stop that starts with a mode
  change has the new mode, and a sample stamped at the Execute instant is a `running` sample whatever order the PLC
  listed them in. Modes and alarms stored at the same instant as points come before and after them respectively
  (live, events of different messages arrive in bus order; only ties inside one message are fully ordered).

#### Alarm timing and the distinct alarm count (decided 2026-12-08)
- The PLC delivers alarms late, and again and again: on 19 Nov 45 % of the stacker-7 alarm activations arrived more than
  300 s after their own timestamp (median 268 s, max 955 s), and 5 796 messages carried 1 238 distinct activations.
- **An alarm keeps its own timestamp when it is at most `ALARM_LATE_MAX_S` = 1200 s (20 min) older than its gateway
  time**, or at most 300 s ahead of it (`trusted_alarm_time`, applied by the MAA parser, so the stored time is the one
  both the live and the recompute path read). Anything older, or further ahead, gets the gateway time. Tag points,
  counters and modes keep the 300-s rule both ways (their timestamps drive the state, so a wrong one is worse).
- **`alarm_count` counts distinct activations**: one per `(alert_number, alarm timestamp)` of an active `alarm`-class
  alarm, per stop. A re-report with a new `event_id` is the same activation and counts once (the journal still lists
  every stored message). The pipeline's duplicate key is (stacker, number, state, time, text); the stop detector's
  buffer holds one entry per (time, number) and, when one activation arrives with two texts, keeps the smaller text,
  so `first_alarm` does not depend on which arrived first.
- **A late alarm belongs to a stop by its own timestamp**, on both paths: the stop's window is 120 s before the start to the
  end. Every stop stays open to alarms for `LATE_ALARM_WINDOW` = `ALARM_LATE_MAX_S` + 300 s skew + 120 s lookback
  (1 620 s, 27 min) of its stacker's data time after it ended: an alarm stamped at the stop's end arrives up to 20 min
  later, by when the stacker's newest point may be stamped 300 s ahead of the gateway, and the window must still
  reach back to the stop's lookback. (`ALARM_LOOKBACK`, `LATE_ALARM_REACH` = 1 500 s and `LATE_ALARM_WINDOW` are
  constants of `core/clock.py`; the heal, the catch-up and the template validator use them.) The buffer of alarms that
  came before a stop keeps activations for as long, so an alarm stamped 30 s before a stop's start that arrives ten
  minutes after it still becomes its `first_alarm`. Such a late alarm revises the stop (`updated`, also an ended stop)
  and its incident (title from the first stop's `first_alarm`), also when the incident is already `resolved`;
  rca-detect writes and publishes the revised rows. Memory is bounded by pruning on data time.
- **One expiry for stops and incidents.** When the window has passed, the detector drops the stop from its hold and
  hands it out once (`take_released`); the pipeline passes it to `IncidentBuilder.release` after the builder's tick,
  and the builder forgets an incident (and its dismissal) when all of its stops are released. So a late alarm revises
  the incident exactly as long as it can still revise the stop, and an ended incident is resolved before it is
  forgotten. A running stop is never released.
- **A stop revision never drops an incident link.** The stop upsert keeps the stored `incident_id` when the new row
  has none (`incident_id = COALESCE(new, stored)`), in both stores; a non-null new link replaces the stored one. The
  rule is a second line of defence behind the expiry above (a revision that comes from the detector alone, for a stop
  that never joined an incident, carries no link).

### 4.2 Incidents
- An incident is **created when a stop reaches `stop_min_s` (30 s)** while still running (checked on every event and
  on the 5-s tick), so it is `open` during the stop. Short stops never create an incident.
- **Every time-driven decision of a stacker uses the stacker's own clock**, not the shared source clock. That covers the
  30-s creation, the 120-s resolution, the downtime of an open incident, the merge window and the stale / `data_gap`
  decision. The clock is the stacker's newest trusted *tag-point* time (not its alarms or modes, not another stacker's
  data), plus, while it is quiet, the time that has passed since that point arrived less a 30-s jitter allowance
  (`STACKER_JITTER`), and it never goes backwards. "Time that has passed" is counted on the shared source clock as an
  elapsed counter, not as a position, so another stacker's PLC offset does not enter it; one step of the shared clock
  counts at most 30 s (`STACKER_STEP_CAP`), so a stacker that shows up for the first time far ahead, or a gap in a
  replay, cannot age the others. That one capped step is exactly the size of the jitter allowance: a stacker that
  leads by up to 300 s (the skew rule's limit) and appears for the first time moves the shared clock once, which
  counts 30 s for every other stacker and uses their allowance up, so a quiet stacker's own clock stands still for that
  moment; it never runs ahead. (The same 30 s is the stop minimum, so a quiet stacker's incident comes one allowance
  later than an active one's.) The shared clock (wall clock live, newest event in replay) still ages the dedupe
  memory, heartbeat and retention, and out-of-scope stackers still move it, but they never decide another stacker's
  incident. (Stacker 8's PLC clock runs 49 s ahead of the gateway on the 19 Nov file: deciding on the shared clock
  promoted an 8-s stop of stacker 7 to an incident live that the recompute never saw.) A stacker that goes quiet in a
  stop gets its incident about 30 s + the allowance (60 s) after its last point, its resolution 120 s + the allowance
  after the stop ended, and a `data_gap` after 300 s + the allowance. A stacker with no tag point yet is on the source
  clock. Live, catch-up and recompute use the same rule.
- **Merging:** any stop (short or not) that starts within `incident_merge_s` (default 120 s) of the end of the stacker's
  latest *non-dismissed* incident joins it and adds its duration to `downtime_s` (restart attempts are one problem). A
  short stop *before* an incident is only logged, not linked. Dismissed incidents never absorb new stops; a new stop
  after one opens a fresh incident. `incident_merge_s` must be below `LATE_ALARM_WINDOW` (1 620 s): the builder forgets
  an incident only after the detector released its stops, so a stop inside a longer merge window would find the
  incident already forgotten (the template refuses a larger value).
- Status: `open` (a stop is still running, or ended less than `incident_merge_s` ago) → `resolved` · `dismissed` (a person
  said it wasn't a real stop; reason required; allowed while open — the incident stays dismissed and keeps its ongoing
  stop). Phase 4 adds analysis states.
- **The priority-stop banner is driven by a stop still in progress**, not by incident status: during the 120-s grace
  period after a restart the banner is gone while the incident is still `open`.
- **Stable ids:** `id = uuid5(NAMESPACE, f"{stacker}|{first_stop.started_at.isoformat()}")`, so `recompute` recreates the
  same id whenever the first stop is unchanged; links and later Phase 4/5 references survive a recompute.
- Fields: `id` (uuid, as above), `stacker`, `title` (first alarm's text without the `GVL_…`/`DE:` tail, else "Stop on stacker NN"),
  `started_at`, `ended_at?`, `downtime_s` (sum of its stops), `stop_count`, `manual`, `status`, `dismissed_by?`,
  `dismissed_at?`, `dismiss_reason?`, `source`, `created_at`, `updated_at`.
- **Timeline** (built on read): window `[started_at − 10 min, (ended_at or now) + 2 min]`; items: PackML transitions,
  mode events, alarm activations/resets (non-ignored by default; `info` hidden by default), anomalies, the stops. Each item
  carries station code so the UI can group by station. **A cut is never silent:** alarms (up to 5 000, all kinds, ignored
  and info included, whatever the filters show) and anomalies (up to 1 000) are read oldest first with one row more
  than the cap, so a cut drops the end of a very long window, not its lead-up, and `IncidentDetail.truncated` is true
  when either read exceeded its cap (the page then says so). PackML state and mode points are read without a cap, so
  the lane ends on the true last state; the state the window starts with is looked up `RETENTION_DAYS` back.

### 4.3 Anomalies
- Run only on the RCA-scope stacker, only on numeric process tags (not counters, PackML, production rates or remaining-material
  tags), and only while the stacker is `running` — values collapse at a stop, which is a consequence, not a signal.
- Detectors (pluggable `Detector` protocol, parameters per tag pattern in the template, these defaults):
  - **Rolling z-score:** 30-min window, min 60 samples; flag when |z| ≥ 4 for ≥ 3 consecutive samples.
  - **EWMA:** α = 0.05 on mean and variance; flag when the deviation exceeds 4σ for ≥ 3 consecutive samples (`min_std`
    0.01, no judgement before 60 samples). It is a **level-shift detector**: the baseline is frozen while a sample is
    flagged, so a step stays flagged until the signal is back inside the band (a short stop inside that time can open a
    second anomaly), and only samples taken while the stacker runs update it. A level that stays changed is a new
    normal: after `rebaseline_s` (30 min) of flagged data time the sample is reported as inside, which closes the
    anomaly, and the detector re-seeds from that value and warms up again (ledger ruling P9). A **slow drift** is
    followed by the mean and absorbed by the variance, so it is never flagged (ruling P8; on the engineer review
    list). The z-score has the same `min_std`.
  - **Threshold rule:** optional `min`/`max` per tag in the template (none configured yet — real limits are 0 on this
    stream); flag while outside.
- An anomaly runs from its first flagged sample to the first sample back inside; fields: `id`, `stacker`, `asset_path`, `tag`,
  `detector`, `started_at`, `ended_at?`, `peak` (value), `score` (max |z| or σ), `direction` (`high`|`low`), `source`.
- An anomaly that overlaps an incident's timeline window is linked to it.

### 4.4 Alarm ignore list
- Template key `alarm_ignore`: list of `{pattern: <regex>, reason: <text>}` and/or `{alert_number: N, reason}`. A pattern
  is searched in the alarm text without its trailing CR/LF, ignoring case, with `.` also matching a line break inside the
  text (the same on both stores: Python `re.IGNORECASE | re.DOTALL`, Postgres `~*`); inline `(?…)` groups are refused so
  the two engines cannot drift apart. The first draft is the list in `config/stacker.yaml` (it supersedes the patterns
  this section first named): "duplex detection not enabled", "double[- ]sheet detection not", "camera (is )?not
  (on|turned on|running automatically)( |/|$)" (the boundary keeps a word that merely starts with "on", such as "camera not online", out of it)
  and "not in auto(matic)? operation". On the engineer review list.
- Ignored alarms are still stored and shown in the journal (marked "ignored", with the reason). They are excluded from:
  stop `first_alarm`/`alarm_count`, the incident timeline (unless "show ignored" is on), and the overview's top-alarm card and
  alarms-per-stacker counts (a Phase 1 behaviour change).

### 4.5 Rebuild and catch-up
- **Catch-up on start:** rca-detect first replays the store for every RCA-scope stacker, then switches to the live bus.
  Its emit window starts at `min(latest stored stop start − 10 min, newest stored event − 1 740 s)` (or the newest stored
  data − 1 h − 10 min if there is no stop), so a late alarm that was stored for an older stop after rca-detect last wrote
  it is applied too; it reads events up to `now + 300 s` (a stacker's PLC clock may lead the gateway by that much).
  Stops that happened while it was down are therefore recorded. A stop in progress keeps its true `started_at`. The
  stop identity makes this idempotent.
- **Heal after a bus gap:** the bus is QoS 0, so after every reconnect rca-detect feeds the stored events from the
  start of the outage, less `LATE_ALARM_REACH` (1 500 s: an alarm stamped that long before the outage may only now be
  stored), to `now + 300 s`; the pipeline's de-duplication drops what it already had. The time that anchors the start
  follows events of RCA-scope stackers only. **While the bus is down or a heal is pending the 5-s ticker does not
  tick** (nothing new is known, and a tick would age a quiet stacker into a `data_gap` or split an anomaly that a
  recompute would not). If the bus never connects the ticker never runs; detection is blind then anyway.
- `python -m rca.workers.detect recompute --stacker 7 --from <iso> --to <iso>` deletes and recomputes stops, incidents
  and anomalies (derived data only) for the window from stored tag points, alarms and modes. Needed after an ignore-list or
  detector change, and after `reset-twin` + replay. Dismissals inside the window are kept by matching `(stacker, started_at)`
  of the incident's first stop. **It assumes no dismissals while it runs:** the dismissals are read and the rows deleted in
  separate transactions (the store commits per call, so one transaction cannot span the replay), so a dismissal made
  between the two is lost with the deleted row, and one attempted while the rows are gone gets a 404.
- **Recompute reproduces what operators saw.** The live path, the catch-up and `recompute` give the same stops, incidents
  and anomalies (ids and every field), because they decide on the same data: the stacker's own clock (§4.2), one tie
  order (§4.1) and alarms attached by their own timestamps (§4.1, "Alarm timing").
  `test_live_and_recompute_produce_the_same_rows` feeds one sequence both ways (a skewed second stacker, late and
  re-reported alarms included) and compares every row. A catch-up replays from 2 h before its first emitted item
  (`PRE_ROLL`): the EWMA baseline stays frozen while a level is flagged (up to 30 min) and only running samples
  update it, so the replay has to start well before for its anomaly scores to equal the live ones (60 min changed
  four scores on the 19 Nov replay, 90 min added an anomaly, 120 min reproduced every row). Known limit: in replay mode the live
  worker's source clock only moves with events, while a recompute also ticks every 5 s through gaps; a gap of more
  than 30 s in all stackers' data (one jump of the clock counts 30 s) is therefore seen as 30 s live and in full by the
  recompute. Up to about 330 s (the 300-s `data_gap` limit plus the 30-s allowance) that changes *when*, not *what*, a
  quiet stacker's incident decisions are made; a longer gap can change *what* (a `data_gap` flag on a stop that is
  open during the gap, set by the recompute only). The 19 Nov recording has no such gap, and in production (wall clock)
  both paths see the same elapsed time. A recompute of a stacker that is still silent ticks only up to its last event.
- **One writer at a time:** the live worker holds a Postgres advisory lock (`pg_try_advisory_lock`, fixed key) for its
  lifetime; `recompute` takes the same lock and exits with "stop rca-detect first (docker compose stop rca-detect)" when it
  can't. Catch-up on start runs inside the worker, under its lock.

### 4.6 Retention follows the source clock
- **Retention is 30 days** (decided 2026-12-07; was 14): `RETENTION_DAYS` defaults to 30 in Settings, every `.env.example`,
  the README and the `0001` fallback.
- Replayed data is dated 19 Nov, already older than `RETENTION_DAYS` by the wall clock. Timescale's built-in retention
  policies (wall-clock) would drop it, and a wall-clock purge would delete replayed stops.
- Migration `0004` removes the `add_retention_policy` jobs created by `0001`. rca-detect (the single maintenance writer)
  runs retention every hour against the **source clock**: `drop_chunks(<hypertable>, older_than => clock.now() −
  RETENTION_DAYS)` for the raw hypertables and a `DELETE … WHERE started_at < clock.now() − RETENTION_DAYS` for stops,
  incidents and anomalies. In live mode that is the wall clock, as before; in replay mode it is the newest replayed time.

## 5. Architecture

```
ingest-mqtt ──► Timescale (tag_points, alarm_events, mode_events)
     └──► bus twin/v1/…/{tags,alarm,mode}
                    │
              rca-detect ── StateTracker + StopDetector + IncidentBuilder + Detectors
                    │  writes twin.stops / twin.incidents / twin.anomalies
                    └──► bus twin/v1/<stacker path>/{incident,anomaly}
                                   │
                              rca-api (BusConsumer) ──► WebSocket hub ──► browser
                              rca-api REST reads twin.* ──► Next.js BFF ──► pages
```

- New bus/stream kinds: `IncidentEvent` (`kind: "incident"`, the incident row) and `AnomalyEvent` (`kind: "anomaly"`).
  `StreamMessage` gains `incident` and `anomaly`; `openapi.json` and `lib/rca/api-types.ts` regenerate.
- Alembic migration `0004_incidents` on the `twin` branch: tables `twin.stops`, `twin.incidents`, `twin.anomalies` (plain
  tables, not hypertables — small; indexed by `(stacker, started_at desc)`), unique `(stacker, started_at)` on stops and
  `(stacker, tag, detector, started_at)` on anomalies. Retention: same `RETENTION_DAYS` via a periodic delete in rca-detect.
- Compose: service `rca-detect` from the rca-service image (`python -m rca.workers.detect`), env like ingest-mqtt minus the
  source-broker credentials (it reads only the internal bus and the DB: `twin-app.env` + bus credentials).
- rca-detect publishes with `BusPublisher` (local-only allowlist applies) and is subject to the no-plant-writes tripwire.
- Health: rca-detect logs stats every 60 s and exits non-zero on a dead task (Docker restarts it). rca-api `/v1/meta` gains
  `detect_last_seen` so the UI can show "Detection paused" when it's older than 5 min. It is rca-api's own wall time of
  the last message from rca-detect on the bus: an `incident`, an `anomaly` or a heartbeat (a heartbeat that says
  `live=false`, i.e. still catching up, does not count). **Stops are not published on the bus**; rca-detect publishes
  only incidents, anomalies and the heartbeat, and a stop reaches the UI inside its incident. rca-detect publishes a
  heartbeat every 30 s (`kind: "heartbeat"`, not stored) that rca-api records. The browser compares `detect_last_seen`
  with its own clock (a server wall time in `/v1/meta` is part of the data-access plan, Task 17).

## 6. API (rca-api, `/v1`, all GET unless stated)

- `GET /stops?stacker=&hours=24&include_short=false&limit=200` → the stops that **started** in the window (not the ones that
  overlap it, unlike incidents and anomalies; recompute's seed lookup relies on the start rule, a route-only overlap read
  is a data-access follow-up)
- `GET /incidents?stacker=&status=&hours=168&limit=100` → list, newest first (what overlaps the window)
- `GET /incidents/{id}` → incident + its stops + linked anomalies + timeline items (`?show_ignored=false&show_info=false`)
  + `truncated` (see §4.2)
- `POST /incidents/{id}/dismiss` `{reason}` (1–500 chars) → 200 with the incident; 409 if already dismissed. In Phase 2
  any signed-in user may dismiss and the token's `sub`/`name` is stored; role limits arrive in Phase 5. rca-api writes
  this one field set directly (the only rca-api write) — rca-detect never overwrites a dismissal. rca-detect learns of
  a dismissal on its 5-s tick, asking for the incidents that started within the last day (`DISMISSAL_LOOKBACK`); older
  ones are not in its memory any more.
- `GET /anomalies?stacker=&hours=24&limit=200`, or `?start=&end=` (both, at most 30 days; replaces `hours`) for a fixed
  window such as an incident's; the trends page uses it for its bands
- `GET /alarms` (journal) gains: `station=`, `include_ignored=true`, `q=` (text contains), `before=<iso>` cursor; each alarm
  carries `ignored` and `ignore_reason`.
- `/alarms/top` and `/alarms/per-stacker` exclude ignored alarms.
- BFF (`app/api/rca/[...path]`): allowlist adds `stops`, `incidents`, `anomalies`; POST allowed only for
  `incidents/<uuid>/dismiss` with a JSON body ≤ 2 KB (read with a byte cap, so a chunked body is cut too); a request
  whose `Origin` is present and is not this site's own origin (or its `X-Forwarded-Host`) gets 403 — a TLS reverse
  proxy must therefore pass `X-Forwarded-Proto` and `X-Forwarded-Host`; everything else stays GET-only.

## 7. Pages (blyzk theme, existing shell; copy in `lib/rca/copy.ts`)

```
Overview (added)
┌ ■ PRIORITY STOP ─────────────────────────────────────────────────────────┐
│ Stacker 07 stopped · 4 min · Manual · E separator unwinding correction   │
│ motor limit                                         [Investigate →]      │
└──────────────────────────────────────────────────────────────────────────┘
Incidents  /dashboard/plant/incidents
 Status   Stacker  Started (UTC)   Downtime  Stops  First alarm                         Mode
 ● Open   07       12:21           4 min     1     E separator unwinding correction…    Manual
 ✓ Resolved 07     11:58           6 min     2     Suction cup vacuum abnormal (D)      —
Incident  /dashboard/plant/incidents/<id>
 Header: status · downtime · started/ended · mode · source badge · [Dismiss…]
 Timeline (one time axis, rows per station): PackML band │ alarms ▲ │ mode ◆ │ anomalies ▭ │ stops ■
 Stops table · Anomalies list (link → trends with those tags and the incident window, anomaly bands drawn)
Alarm journal  /dashboard/plant/alarms
 Filters: stacker (pilot | all) · station · type · text · show ignored   · newest first, "Load older"
```

- Sidebar Plant group: Overview, Incidents, Alarm journal, Live trends.
- Stacker page: "Recent incidents" (last 5).
- Trends: `anomalyBands` finally gets data (from `/anomalies` for the shown keys and window); `?from=&to=` URL params to
  open a fixed incident window (live updates off while a fixed window is shown).
- Live: `incident` messages update the banner, the list and an open detail page; "Detection paused" notice from
  `meta.detect_last_seen`. The banner is always mounted on the overview: if the server's first read of the incidents
  failed, it shows "Couldn't load incidents." until the first re-read through the stream (`hello`) works.

## 8. Acceptance on real data

With `reset-twin`, replay of 19 Nov at 10×, and the default template:
- Stacker 7 has about **51 stops, 32 of them ≥ 30 s** (from the CSV analysis, which started stops at PackML 2/7–11 and ended
  them at Execute in any mode — the rule in §4.1). The acceptance check allows ±2 for timestamp handling (the analysis used
  `orig_ts` with the 300-s skew rule and de-duplicated repeated points); a larger difference must be explained in the phase
  report. At most 32 incidents after merging.
- No incident's timeline is dominated by ignored alarms; the top-alarm card no longer shows "duplex detection not enabled".
- Anomaly counts are recorded in the phase report (no target — this tunes the defaults).

Tests: unit tests per detector and for stop/incident rules on synthetic sequences (including the real 2 → 4 → 6 restart,
a 20-s blip, two stops 90 s apart, a stale gap during a stop, a stop while Manual); store contract tests for the new
tables (memory + Timescale); an integration test publishing a scripted fault (PackML 6 → 2, alarm 51176, tension drift)
through the bus and asserting one incident with the alarm and the anomaly on its timeline.

## 9. Risks

- Alarm-text patterns for the ignore list are drafts; wrong patterns hide real alarms (mitigation: journal still shows
  them, marked; engineer review).
- Anomaly defaults will need tuning on QA data with long holds; false positives are cheap (evidence only, never incidents).
- QA-run behaviour (dummy orders, frequent manual switching) inflates stops; the pilot on a production shift may differ.
- Dismiss without roles until Phase 5 (mitigated by storing who and why).

## 10. My calls (correct any)

Execute + Manual stays "suspended" · stop ends only at Execute · 120 s merge window · 30 s minimum · anomaly detection
only while running and only on process tags · z = 4 / 4σ / 3 samples defaults · dismissals by any signed-in user in Phase 2
(stored with who and why) · rca-api's only write is the dismissal · ignored alarms also leave the overview's alarm cards ·
plain tables (not hypertables) for derived data · heartbeat on the bus for the "Detection paused" notice ·
a `recompute` command for derived data · stops end at Execute in any mode · stop times from the data points ·
incident created at 30 s into a stop · short stops after an incident merge into it, before it don't · dismissed incidents
absorb nothing · banner driven by an in-progress stop · deterministic incident ids (uuid5) · catch-up recompute on start ·
advisory lock so recompute and the live worker never run together · retention moves from Timescale policies to a
source-clock job in rca-detect · acceptance numbers ±2.

## 11. Left to the builder

Exact SQL indexes, detector internals within the defaults, timeline rendering details (SVG vs recharts), page layouts
within the sketches, pagination sizes, copy wording within the copy module's tone.
