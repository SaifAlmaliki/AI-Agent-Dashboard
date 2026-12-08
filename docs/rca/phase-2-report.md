# Phase 2 report: stops, incidents, anomalies

Date: 2026-12-08 · Commits: `250c328..b949bd5` (38 commits, Tasks 1 to 16 with their review fixes) plus the docs commit `docs(rca): phase 2 complete`.
Design: [phase-2-design.md](phase-2-design.md). Plan: [phase-2-plan.md](phase-2-plan.md). Parent: [PLAN.md](PLAN.md). Previous phase: [phase-1-report.md](phase-1-report.md).

Phase 2 turns the Phase 1 twin into something an operator can act on. A new worker, `rca-detect`, watches stacker 7, writes a
stop log, groups stops into incidents and flags unusual process values (anomalies). The Plant pages show a priority-stop
banner, an incident list with a timeline per incident, an alarm journal and anomaly bands on the trend chart. The plant is
still read-only: the tripwire test `test_no_plant_writes.py` passes unchanged, and `rca-detect` publishes only through the
local bus publisher. The only write the API gained is the dismissal of an incident, and it goes to the twin database.

## What changed

**rca-service** (`services/rca-service`)
- `rca-detect` (`workers/detect.py`, `detect_replay.py`, `runtime.py`): the only writer of stops, incidents and anomalies. It holds a Postgres advisory lock, catches up from the store after a start and after every bus gap, follows the bus, ticks every 5 s, sends a heartbeat every 30 s and runs retention every hour. `python -m rca.workers.detect recompute` rebuilds a time range from the stored events. The shared worker plumbing (retry, supervised tasks, stats, entrypoint) moved to `workers/runtime.py` and `ingest_mqtt` uses it too.
- Detection (`detect/`): PackML option-A state (`state.py`), `StopDetector`, `IncidentBuilder` (30 s minimum, 120 s merge, deterministic ids), anomaly engines (rolling z-score, EWMA, threshold), `DetectPipeline` (de-duplication, ordering, emit window) and `build_timeline`.
- Storage: migration `0004_incidents` (tables `twin.stops`, `twin.incidents`, `twin.anomalies`; removes the Timescale retention policies; `twin.drop_raw_chunks()`), `DerivedStore` with an in-memory and a Timescale implementation (dismissals survive rewrites), new store methods (`iter_events`, `points`, `modes`, `drop_raw_before`, alarm filters).
- Config (`config/stacker.yaml`): `alarm_ignore` list, `stop_min_s` 30, `incident_merge_s` 120, anomaly defaults. `RETENTION_DAYS` is 30 everywhere.
- API: `stops`, `incidents` (list, detail with timeline, `POST .../dismiss`), `anomalies`, the alarm journal with the ignore list, `detect_last_seen` in `/v1/meta`, `incident` and `anomaly` frames on the WebSocket. `openapi.json` and `lib/rca/api-types.ts` regenerated.

**Next.js**
- Priority-stop banner and "Detection paused" notice on the overview; five latest incidents on the stacker page.
- `/dashboard/plant/incidents` (filters, live updates) and `/dashboard/plant/incidents/[id]` (SVG timeline per station with PackML bands, alarms, anomalies and stops; accessible list; "Show ignored" and "Show info"; Dismiss with a reason).
- `/dashboard/plant/alarms`: alarm journal (filters, ignored alarms shown with their reason, "Load older").
- Trends: anomaly bands per series, live updates from the stream, and a fixed incident window (`from`/`to`) with "Back to live".
- BFF allowlist gained `stops`, `incidents`, `anomalies` and one POST (`incidents/<uuid>/dismiss`, JSON up to 2 KB). Shared hooks `use-source-now`, `use-incident-list`, `PlantMetaProvider`.

**Infrastructure and docs**: `rca-detect` service in `docker-compose.yml`, env examples, `scripts/dev-replay.ps1 -Speed`, README and CLAUDE.md file map.

## How to run it

1. Same as Phase 1: `scripts\dev-replay.ps1` (Windows; do not redirect its output with `2>&1` in Windows PowerShell 5) starts db, mosquitto, migrate, rca-api, ingest-mqtt, rca-detect and then the replay. The replay of the 19 Nov recording takes about 50 minutes at 10x.
2. Reset only the plant data (Windows; `make` is not needed): `docker compose stop rca-detect rca-api`, `TRUNCATE twin.tag_points, twin.alarm_events, twin.mode_events, twin.tag_names, twin.stops, twin.incidents, twin.anomalies`, `docker compose start rca-detect rca-api`. Never `docker compose down -v`.
3. Recompute one stacker: `docker compose stop rca-detect`, `docker compose run --rm -T rca-detect python -m rca.workers.detect recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`, `docker compose start rca-detect` (details in the service README).
4. Next.js as in Phase 1. Pages: Plant overview, Incidents, Alarm journal, Live trends in the sidebar.

## Test results (2026-12-08, commit `b949bd5`)

| Check | Result |
| --- | --- |
| `uv run ruff check src tests` | All checks passed |
| `uv run pytest -q` (unit, test containers configured) | 763 passed, 1 skipped (a simulator test that needs `RCA_TEST_OPCUA_ENDPOINT`), 70 deselected |
| `uv run pytest -m integration -q` (test DB, test broker, OPC UA simulator) | 74 passed, 763 deselected (32 s). Without the simulator endpoint: 70 passed, 1 skipped |
| `npm test` | 177 tests, 177 pass, 0 fail |
| `npx tsc --noEmit` | no errors |
| `npm run build` | succeeded; `/dashboard/plant`, `incidents`, `incidents/[id]`, `alarms`, `stackers/[stacker]`, `trends` are dynamic |

Phase 1 ended at 370 unit and 34 integration Python tests and 75 Node tests.

## Acceptance on the 19 Nov replay

Reset, then `scripts\dev-replay.ps1 -Speed 10` with `TWIN_SOURCE_MODE=replay` and the default template. The replay sent 720,776
messages and exited (`replay_done`) after 51 minutes. **The recording covers 06:11 to 12:23 UTC on 19 Nov, not a whole
day**, so the replay is shorter than the 2.4 h I planned for. Nothing was skipped or sped up. No `error` or `warning` line in the `rca-detect` log.

| Check (stacker 7) | Target | Result |
| --- | --- | --- |
| Stops | 51 ± 2 | **52** |
| Long stops (30 s or longer) | 32 ± 2 | **33** |
| Stops with a data gap | n/a | 0 |
| Incidents | ≤ 32 | **10** (9 resolved, 1 open) |
| Anomalies | recorded, no target | **96** |

Both stop numbers are inside the tolerance, so I did not look for the extra stop in each count (the CSV analysis used `orig_ts` and removed repeated points; the replay applies the 300-s skew rule).

What the numbers look like:
- 52 stops: 19 shorter than 30 s (all but one are logged inside an incident, within 120 s of it), 33 of 30 s or longer. 38 of the 52 stops are manual (mode 2 or 3), 28 of the 33 long ones. Stop time adds up to 4.26 h of the 6.2 h recording; average long stop 469 s, longest 4,894 s. PackML state at start: 7 (20 stops), 2 (18), 11 (9), 10 (5).
- 10 incidents is far below the ceiling because stops chain: a stop within 120 s of the end of an incident joins it. The biggest incident (`3cd43d03…`, 08:19 to 10:08) holds 14 stops over 1 h 49 min; the next has 5 stops and 4,517 s of downtime. One long, restarting problem is one incident by design, but a list of 10 hides how many separate stops are inside.
- The incident that is still open (`a05e3208…`, 12:00:19) was open when the recording ended. The source clock stops at 12:23:44, so it never resolves.
- 27 of 52 stops (18 of the 33 long ones) have a first alarm; 582 alarm activations are counted over all stops (see open decision 3).
- Anomalies: 91 EWMA (51 high, 40 low) and 5 z-score. They sit on six tags: `e_stacking_separator_tension` 41 (40 EWMA, 1 z-score), `d_stacking_separator_tension` 28 (26, 2), `c_stacking_separator_tension` 22 (22, 0), `anode_main_pipe_air_speed` 2, `anode_traction_pressure` 2, `anode_main_traction_pipe_air_speed` 1. Average duration 9.8 s, longest 118 s. 83 of the 96 are inside an incident window (10 min before to 2 min after).
- **Product question (one drift, two anomalies):** 4 of the 5 z-score anomalies overlap an EWMA anomaly on the same tag. In this replay that is only 4 duplicates in 96 rows, because EWMA fires far more often than the z-score. Showing both is cheap today; merging per tag in the UI would only matter if the z-score were made more sensitive. Your call.

Checks on the API and pages (dev token, headless):
- `/v1/alarms/top?stacker=7&hours=168` no longer lists "duplex detection not enabled"; the top alarm is 42186 (D, motor in the wrong location, 114 reports).
- Timelines of the three biggest incidents (`3cd43d03`, `71ce220f`, `0ff9de00`): 428, 394 and 74 alarms shown by default, 0 ignored, 0 info, 0 "duplex detection not enabled". With `show_ignored=1&show_info=1` the same incidents show 2,297, 1,439 and 349 alarms (1,163, 721 and 141 of them ignored).
- `/v1/meta.detect_last_seen` follows the wall clock (about 2 s behind).
- Stopping `rca-detect` for 6 minutes (stopped 05:29:15, checked 05:35:42 UTC): the overview HTML contains "Detection paused"; after the start `detect_last_seen` is current again within 45 s.
- Production build served on port 3000 with the app database URL set in the process only, a temporary session for dev@example.com (deleted afterwards, no session left). All pages answer 200 with the expected copy:

| Page | Found |
| --- | --- |
| `/dashboard/plant` | PRIORITY STOP, Investigate, Replay, Read-only |
| `/dashboard/plant/stackers/7` | Recent incidents, Replay |
| `/dashboard/plant/incidents?hours=720` and `?status=bogus` | Incidents, Downtime, Replay (bogus status falls back, 200) |
| `/dashboard/plant/incidents/<id>` (largest and smallest) | Timeline, Stops, Dismiss; the largest page is 0.9 MB, 3 MB with `show_ignored=1&show_info=1` |
| random UUID, `not-a-uuid` | 404, 404 |
| `/dashboard/plant/alarms`, `?ignored=0`, `?q=%25` | Alarm journal, Ignored; no "duplex detection not enabled" with `ignored=0` |
| `/dashboard/plant/trends` and the anomaly link from the incident page | Anomaly period; the link gives "Fixed window", "Back to live" |

I did not dismiss an incident in this run (Task 14 tested 200, 409 and the "Dismissed by" line), so the replay data stayed untouched.

## Recompute identity

`docker compose stop rca-detect`, then `recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`:
`stops=52 short=19 incidents=10 anomalies=96 dismissals_kept=0 dismissals_dropped=0 event_errors=0`.

**The counts are identical, but the rows are not fully identical.** I compared every row before (live run) and after:

| Table | Live run | After recompute | Differences |
| --- | --- | --- | --- |
| `twin.stops` | 52 | 52 | none in ids or fields, except `incident_id` of one short stop |
| `twin.incidents` | 10 | 10 | 9 same ids. One id differs: live `4486c0d8…` (07:53:16, 12 stops), recompute `f35d46db…` (07:53:40, 11 stops) |
| `twin.anomalies` | 96 | 96 | 94 same ids. Two EWMA anomalies start 0.5 s later in the recompute (10:36:43.098 vs .598 on `d_stacking_separator_tension`; 11:36:37.680 vs 38.183 on `c_stacking_separator_tension`), which changes their ids and scores slightly |

Also, the open incident's downtime depends on the last tick (1,378.8 s live, 1,317.5 s after recompute); that is not a defect.

What happened with the incident: the first stop of the live incident is an 8-s stop (07:53:16 to 07:53:24, state 7). In the live run it ended up
inside the incident that the next stop (07:53:40, 101 s) created, so the incident's first stop and therefore its id come from
the short stop. The recompute treats the 8-s stop as a short stop that nothing precedes: it is only logged, and the incident
starts at 07:53:40. By the written rule ("a short stop before an incident is only logged") the recompute is the correct reading;
the live run linked the short stop, most likely because the 30-s check fired for it before its end was processed. I did not
establish why. What I checked and ruled out, from the replay file: the Execute (6) point that ends the stop reaches the gateway only 0.5 s after its data time, and no alarm is stamped ahead of the gateway around that time, so neither late data nor a future timestamp moved the clock. The two anomaly differences are 0.5 s (one sample) and both sit inside incidents (10:26 to 10:39 and 11:34 to 11:41), where the status changes between running and stopped; that points to the order in which a tag point and a PackML point are processed. Both observations suggest an arrival-order effect in the live path (events are flushed once per second, which is ten seconds of data at 10x replay), which would be much smaller at the real rate. That is a hypothesis, not a result.

I did not change code or config. This is a **genuine finding for you to rule on**, because the design promises that a recompute reproduces what operators saw ("same first stop, same id"). Options: (a) accept it and document that recompute is the reference; (b) make the live path order by data time with a small reorder buffer; (c) add a replay-slice parity test that compares live (10x) and recompute and fix what it finds. A second recompute gave byte-identical rows to the first, so recompute itself is deterministic. The database now holds the recomputed rows (`f35d46db…`, the two later anomaly ids); `rca-detect` was started again and its catch-up changed nothing but the open incident's downtime.

## Open decisions for you

1. **Live versus recompute ids** (above): choose (a), (b) or (c).
2. **Ignore-list review.** The `alarm_ignore` list in `config/stacker.yaml` was built from the data (it hides "duplex detection not enabled", camera and similar info prompts). A PowerCo engineer should confirm it, because ignored alarms also leave `first_alarm` and `alarm_count`. "Show ignored" in the journal and on the incident page makes every ignored alarm visible with its reason.
3. **`alarm_count` definition.** It counts alarm-class messages, not distinct alarms. The recording repeats alarm messages: of 5,796 alarm messages for stacker 7, only 1,238 are distinct (alarm number, alarm time, state); 4,558 are repeats with a new event id, and the de-duplication key includes the event id. Example: the stop at 07:53:16 shows `alarm_count` 4, but those are four re-reports of one alarm activation stamped 07:53:01. Totals over all stops (582) are inflated by the same factor. Counting distinct (alert_number, state, alarm time) would be a small change in `detect/stops.py` and the pipeline's alarm key; I did not make it.
4. **Alarms that arrive late (the ledger item "check the CSV for alarms arriving > 5 min late").** I checked the replay file. Of the 1,238 distinct alarm events of stacker 7, 559 (45%) reach the gateway more than 300 s after their own timestamp (median lag of the first sighting 268 s, maximum 955 s, about 16 min); other stackers go up to nine days. The 300-s skew rule (Phase 1) then stamps these alarms with the gateway time, so they appear up to 16 minutes later than they happened. Tag points are not affected (none are skewed). This can move `first_alarm` and the alarm timeline, and Phase 4 uses both. Decide before Phase 4 whether the original alarm time should be trusted for alarms (they are re-reports of an older activation, not clock errors).
5. **Anomaly defaults and the product question** (one drift, two anomalies; see above). Defaults: z-score window 30 min, 60 samples, |z| ≥ 4 for 3 samples; EWMA α 0.05, 4σ for 3 samples, `min_std` 0.01, re-baseline after 30 min flagged. 88 of the 96 anomalies are EWMA flags on the three separator-tension tags, so the thresholds are worth a look with an engineer before they drive RCA in Phase 4.
6. **Chart palette** (still open from Phase 1): the five theme chart colours are all blue.
7. **Repo `.env`** (user item): the root `DATABASE_URL` points at CloudHike, not at the local compose database. The plant page checks above overrode it in the process. Confirm that this is intended (one-database requirement).
8. **Local `services/rca-service/.env`** (not committed): it has `RETENTION_DAYS=14`, the example says 30. The retention log line (`cutoff 2026-11-05`) shows 14 days is what runs here. Change it if 30 is meant.

## Pending human browser checks (Tasks 12 to 16)

No browser was available; every page was checked as server-rendered HTML and through the API only.

- **Overview and banner (Task 12):** the banner appears and disappears live as a stop reaches 30 s and ends or is dismissed; kill the WebSocket (restart rca-api) during a stop and see the banner reconcile; replay at 10x shows the duration moving every 5 s, a paused replay keeps it constant; sidebar active states, collapsed-icon tooltips, mobile sheet closing; 390 px layout of banner, notice and recent incidents; dark mode of the destructive alerts and badges; "Couldn't load incidents." with rca-api failing only for incidents.
- **Incident list (Task 13):** a row appears or updates when a stop reaches 30 s, ends or is dismissed, and leaves when it stops matching the filter; click anywhere on a row (except the title text), Tab to a row link and see ring and highlight; hover the title for the tooltip; 390 px (table scrolls sideways, filter links wrap, 44 px targets); dark mode of the badges; restart rca-api mid-session and see the list reconcile.
- **Incident page (Task 14):** tooltips on bands, marks, anomaly and stop shapes; the `<details>` list reads in time order; Dismiss dialog (Tab order, Esc, focus trap, focus back to the button, counter, disabled submit on empty or 501 characters, error with rca-api stopped, 409 from a second tab); after a successful dismiss focus lands on the "Dismissed by" line; live refresh while an incident is open (at most one per 5 s, after a reconnect); flapping bands (hatched look, tooltip), 12-h tick spacing; a replay Execute interval in manual mode paints as Suspended; 390 px (timeline scrolls sideways, 44 px buttons) and dark mode.
- **Alarm journal (Task 15):** "Load older" appends without duplicates and stops at the last page, a second fast click does nothing, stopping rca-api shows the inline error and "Try again" works; keyboard use of the form (Tab, Enter in the text field, Space on the checkbox), selected values after submit, Reset; focus moves to the table when "Load older" disappears; 390 px (form wraps, 44 px controls, table scrolls) and dark mode; the Ignored badge tooltip shows the reason; the 401 message needs an expired session.
- **Trends (Task 16):** bands drawn on the right series and time (the C tag around 12:03 in incident `a05e3208…`) with the legend "Anomaly period"; fixed mode (lines don't move, no stream status line, no range buttons, adding a tag loads it for the same window, URL keeps `from`/`to`, "Back to live" keeps the tags); Brush zoom in both modes; switching 15 min, 1 h, 6 h updates the bands; with several tags each band is outlined and labelled in its own series colour; a new anomaly appears without reload and an ended one stops growing; stop and start rca-api and the bands are re-read; screen reader caption lists the anomalies; 390 px header and dark mode of the band and legend swatch.

## Known limitations

- Headless page checks only (above). Stream frames (`incident`, `anomaly`) and reconnect behaviour of the new pages are covered by unit tests, types and server HTML, not by a browser.
- Dismiss has no roles until Phase 5: any signed-in user can dismiss, with their name stored. Dismissal races rca-detect: `rca-detect` learns about new dismissals on its 5-s tick. For up to 5 s after a dismissal its builder still treats the incident as open, so the frame it publishes can say `open` or `resolved`, and a stop that starts in that window can still join it. The store never overwrites a dismissal (the upsert keeps who, why and when), and the next tick corrects the builder.
- Only stacker 7 is analysed. Detection and the journal exist for the replay only; the live broker was never connected.
- EWMA is a level-shift detector: slow drift is not flagged (ledger ruling P8), and a permanent level change shows as one anomaly of at most 30 minutes (P9). A short stop inside that 30 minutes can open a second one.
- Incidents chain: a run of stops each within 120 s of the previous one is one growing incident (the 14-stop, 1 h 49 min one above).
- The incident page is heavy for noisy incidents (0.9 MB for the 14-stop incident, 3 MB with ignored and info alarms, one earlier noisy incident had 2,025 PackML flaps). Bands are merged, but alarms still appear twice (SVG and list).
- `/v1/alarms` caps `hours` at 168 although retention keeps 30 days (plan, Task 15).
- "Detection paused" uses the wall clock and also shows during a long start-up catch-up (ruling P13); that is accurate (not detecting live yet).
- After a missed stream frame the banner and lists reconcile on the next `hello`; the first `hello` after a page load is not a re-read (ruling P16), so a frame lost in that gap shows after the next reconnect or reload.
- The anomaly list on the incident page is cut at 1,000 and the alarms at 5,000 for very long open incidents (oldest dropped).
- The overview opens two WebSockets (grid and banner); every incident filter click remounts the list and opens another.
- Deferred review minors are listed in `.superpowers/sdd/phase-2-plan/progress.md` (ledger); none block use.
- Replay data ends at 12:23:44; the open incident stays open and its downtime stops growing with the source clock.
