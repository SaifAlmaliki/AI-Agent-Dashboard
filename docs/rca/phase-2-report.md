# Phase 2 report: stops, incidents, anomalies

Date: 2026-12-08 · Commits: `250c328..b949bd5` (38 commits, Tasks 1 to 16 with their review fixes), the docs commit `docs(rca): phase 2 complete`, and Task 18 (live/recompute parity and alarm timing, added after the first acceptance run): `a3053d5`, `7848e15`, the docs commit `docs(rca): phase 2 acceptance after parity fixes`, and the review fixes (ruling P26): `f1faa2c`, `40c2bf8` and the docs commit after them. The acceptance and identity sections below are the last re-run (after P26); what the first run found is kept under "Recompute identity".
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

## Test results (2026-12-08)

At `b949bd5` (Task 17), `7848e15` (Task 18) and `40c2bf8` (after the review fixes; Python only, the Next.js side was not touched, so its numbers are those of `b949bd5`):

| Check | `b949bd5` | `7848e15` | `40c2bf8` |
| --- | --- | --- | --- |
| `uv run ruff check src tests` | All checks passed | All checks passed | All checks passed |
| `uv run pytest -q` (unit, test containers configured) | 763 passed, 1 skipped (a simulator test that needs `RCA_TEST_OPCUA_ENDPOINT`), 70 deselected | 785 passed, 1 skipped, 71 deselected | 798 passed, 1 skipped, 71 deselected |
| `uv run pytest -m integration -q` (test DB, test broker) | 74 passed with the OPC UA simulator; without it 70 passed, 1 skipped | 71 passed, 1 skipped (no simulator endpoint set) | 71 passed, 1 skipped (the two test containers had been removed and were recreated as the README says) |
| `npm test` | 177 tests, 177 pass, 0 fail | not re-run (no change) | not re-run |
| `npx tsc --noEmit` | no errors | not re-run (no change) | not re-run |
| `npm run build` | succeeded; `/dashboard/plant`, `incidents`, `incidents/[id]`, `alarms`, `stackers/[stacker]`, `trends` are dynamic | not re-run (no change) | not re-run |

Phase 1 ended at 370 unit and 34 integration Python tests and 75 Node tests.

## Acceptance on the 19 Nov replay

Run three times: at `b949bd5` (Task 17), at `7848e15` (after Task 18) and at `40c2bf8` (after the review fixes). Each time: reset
(README steps), then `scripts\dev-replay.ps1 -Speed 10` with `TWIN_SOURCE_MODE=replay` and the default template. All three replays sent 720,776
messages and exited (`replay_done`) after 51 minutes. **The recording covers 06:11 to 12:23 UTC on 19 Nov, not a whole
day**, so the replay is shorter than the 2.4 h I planned for. Nothing was skipped or sped up. The numbers below are from the last run; the other two
had the same counts, and the last two the same rows (file hashes of the dumps are equal). The last run's `rca-detect` log has no `error` line, `event_errors` 0, `write_dropped` 0, and 11 `write_retry` warnings (9 incident, 2 stop writes) in the first 17 minutes: a 10-s database timeout, retried at once. `ingest-mqtt` logged the same `TimeoutError` in the same seconds (09:00:09 and 09:00:51 UTC), so the database stalled, not rca-detect. I did not find the cause (open decision 6); the first run had none, the second two.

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
- **What moved because alarm timing changed** (the counts of stops, incidents and anomalies did not): alarms now keep their own time and `alarm_count` counts distinct activations. 12 of 52 stops (8 of the 33 long ones) have a first alarm, against 27 (18) in the first run; 232 distinct activations are counted over 23 stops, against 582 messages over 31 stops. A check straight on `twin.alarm_events` agrees: 12 stops have an `alarm`-class activation between 120 s before and 5 s after their start (ignore list not applied), and counting distinct (number, time) activations from 120 s before the start to the end gives 252 over the same 23 stops, 232 after the ignore list. I did not audit the old first alarms one by one; the likely reason is that late arrivals and re-reports were stamped with their arrival time, which put them inside a stop. Incident titles follow: 2 of the 10 incidents have an alarm title (07:53:40 and 10:53:32), the others "Stop on stacker 07". The ten stops whose mode at start changed from 1 to 3 (06:48, 07:59, 08:02, 09:56, 10:26, 10:37:22, 10:37:55, 11:38, 11:53, 12:03) now show the new mode in every path.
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

### After Task 18 and the review fixes: identical, also after a restart

The live run's rows were dumped (`psql -At`, every column of `twin.stops`, `twin.incidents` without row stamps, and `twin.anomalies`, ordered by start). Then, each time against that live dump:

| Step | Command | Result |
| --- | --- | --- |
| rebuild and recreate | `docker compose up -d --build rca-api ingest-mqtt rca-detect` (rca-detect catches up 67,921 events) | stops, incidents, anomalies byte-identical |
| restart | `docker compose restart rca-detect` (catch-up again, 67,921 events) | byte-identical |
| recompute | `docker compose stop rca-detect`, `recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`: `stops=52 short=19 incidents=10 anomalies=96 dismissals_kept=0 dismissals_dropped=0 event_errors=0` | byte-identical |
| recompute again | same command | byte-identical |
| start and catch-up | `docker compose start rca-detect` | byte-identical |

"Byte-identical" is a file comparison of the dumps of `twin.stops` (52 rows), `twin.incidents` (10, including the open incident's downtime, 1,324 s) and `twin.anomalies` (96: ids, scores, times). These live rows are also identical to those of the run before the review fixes, so the new stacker clock changed no result of this recording.

The 96 anomaly ids are the ids of the first run's live path (the sample at the Execute instant counts as `running`). The incident is `f35d46db…` (07:53:40, 11 stops) in every path, as in the first run's recompute: the 8-s stop at 07:53:16 is only logged, as the design says. The open incident's downtime no longer depends on the last tick, because it is measured on the stacker's own clock.

**The restart was not identical at first.** With the 30-minute catch-up pre-roll four EWMA anomalies near the end (11:58 and 12:03 on `d_` and `c_stacking_separator_tension`) kept their ids but got other scores (three by about 1e-6, the C-tension one by 0.14: 5.307 → 5.443). The EWMA baseline is frozen while a level is flagged and only running samples update it, and the stacker runs about a third of the time, so 30 minutes of events hold far fewer than the samples the baseline needs. Ruling P26 asked for 60 minutes; I measured the restart on the stored events of this recording (offline, the same code, only the pre-roll changed):

| Pre-roll | Catch-up events | Restart vs live |
| --- | --- | --- |
| 30 min | 20,063 | 4 anomalies with other scores |
| 60 min | 28,659 | 4 anomalies with other scores |
| 90 min | 46,946 | 1 anomaly more than live |
| 120 min | 67,921 | identical |
| 180 and 300 min | 81,394 and 110,611 | identical |

So `PRE_ROLL` is 120 min, not 60; the live acceptance above ran with it. A time-based pre-roll is still a heuristic: what matters is the number of running samples, which depends on the duty cycle of the stacker (design 4.5).

### The first run (Task 17), before the fixes

`docker compose stop rca-detect`, then `recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`:
`stops=52 short=19 incidents=10 anomalies=96 dismissals_kept=0 dismissals_dropped=0 event_errors=0`.

**The counts were identical, but the rows were not.** (The first version of this report claimed "no field differences" in the stops; that was wrong: `alarm_count` differed on 6 stops and `packml_mode` at the start on 10.) I compared every row before (live run) and after:

| Table | Live run | After recompute | Differences |
| --- | --- | --- | --- |
| `twin.stops` | 52 | 52 | `incident_id` of one short stop, `alarm_count` on 6 stops, `packml_mode` at the start on 10 stops (and `first_alarm` where the alarm counts differed) |
| `twin.incidents` | 10 | 10 | 9 same ids. One id differs: live `4486c0d8…` (07:53:16, 12 stops), recompute `f35d46db…` (07:53:40, 11 stops) |
| `twin.anomalies` | 96 | 96 | 94 same ids. Two EWMA anomalies start 0.5 s later in the recompute (10:36:43.098 vs .598 on `d_stacking_separator_tension`; 11:36:37.680 vs 38.183 on `c_stacking_separator_tension`), which changes their ids and scores slightly |

Also, the open incident's downtime depends on the last tick (1,378.8 s live, 1,317.5 s after recompute); that is not a defect.

The root-cause analysis (the 185,482 parsed events of the file fed through the real pipeline, live-style and recompute-style, changing one thing at a time) found three causes. It was not the 1-s ingest flush or the replay speed: the same result comes out with event-time ticks and no wall clock at all.

1. **A skewed stacker moved the shared clock.** Stacker 8's PLC clock runs 48.7 s ahead of the gateway all day. Its points are kept (under the 300-s rule) and, by ruling P10, advance the source clock. The 30-s incident check used that clock, so stacker 7's 8-s stop at 07:53:16 looked 48 s old when it started and became an incident at once. The recompute reads stacker 7 only, so it never saw that. The recompute was right ("short stops never create an incident"). The same skew made every live resolution and open downtime about 49 s early, and in production (wall clock) a stop of 28 to 30 s could be promoted live but not on recompute. Fixed: time-driven decisions use the stacker's own tag-point clock.
2. **Same timestamp, two orders.** A PackML Execute and a tension sample share one `orig_ts` in one message. Live kept the payload order, the store sorts by station letter, so the sample counted as `running` in one path and `stopped` in the other. That gave the two anomaly ids, about 44 anomaly scores and the mode at the start of 10 stops. Fixed: one order (PackML mode, PackML state, counters, process values) in both paths.
3. **Late re-reports.** The PLC repeats one activation for minutes. Live, only the open stop and the last ended one (for 120 s) took the re-reports; the recompute counted all of them (`alarm_count` on 6 stops). Fixed with the two decisions below.

## Settled since the first run (Task 18)

- **Live versus recompute ids:** fixed, not accepted as a difference (see "Recompute identity"). `test_live_and_recompute_produce_the_same_rows` now feeds one sequence both ways (a second stacker 49 s ahead, an 8-s stop, a state and a mode in one message, three re-reports of a late alarm, a late alarm before a stop's start) and compares every row of stops, incidents and anomalies.
- **Late alarms (your decision):** an alarm keeps its own timestamp when it is at most 20 min older than the gateway time (`ALARM_LATE_MAX_S` = 1200); one further ahead than the existing 300 s, or older than 20 min, gets the gateway time. Tag points, modes and counters keep the 300-s rule. A late alarm attaches to every stop by its timestamp for 27 min after the stop ended (`ALARM_LATE_MAX_S` + 300 s skew + 120 s lookback = 1,620 s) and revises the stop and its incident, also a resolved one (title, `first_alarm`, `alarm_count`); rca-detect writes and publishes the revised rows. On 19 Nov the first sighting of every stacker-7 alarm came within 955 s, and the stored table has the same 1,238 distinct activations as the file, so none fell back to the gateway time. Design §4.1, "Alarm timing".
- **`alarm_count` (your decision):** distinct activations, `(alert_number, alarm timestamp)` of an active alarm; a re-report with a new `event_id` counts once (the journal still shows every stored message). On the recording, 5,796 messages are 1,238 distinct activations; the pipeline's duplicate counter now reads 4,558.

## Open decisions for you

1. **Ignore-list review.** The `alarm_ignore` list in `config/stacker.yaml` was built from the data (it hides "duplex detection not enabled", camera and similar info prompts). A PowerCo engineer should confirm it, because ignored alarms also leave `first_alarm` and `alarm_count`. "Show ignored" in the journal and on the incident page makes every ignored alarm visible with its reason.
2. **Anomaly defaults and the product question** (one drift, two anomalies; see above). Defaults: z-score window 30 min, 60 samples, |z| ≥ 4 for 3 samples; EWMA α 0.05, 4σ for 3 samples, `min_std` 0.01, re-baseline after 30 min flagged. 88 of the 96 anomalies are EWMA flags on the three separator-tension tags, so the thresholds are worth a look with an engineer before they drive RCA in Phase 4.
3. **Chart palette** (still open from Phase 1): the five theme chart colours are all blue.
4. **Repo `.env`** (user item): the root `DATABASE_URL` points at CloudHike, not at the local compose database. The plant page checks above overrode it in the process. Confirm that this is intended (one-database requirement).
5. **Local `services/rca-service/.env`** (not committed): it has `RETENTION_DAYS=14`, the example says 30. The retention log line (`cutoff 2026-11-05`) shows 14 days is what runs here. Change it if 30 is meant.
6. **Database write timeouts (open, cause unknown).** In the last two replays `rca-detect` and `ingest-mqtt` logged `write_retry` with `TimeoutError` (10-s write timeout) in the first minutes, in the same seconds, so the database stalled for more than 10 s; every write succeeded on retry and nothing was dropped. Not seen in the first replay and not related to the Task 18 code (the write path did not change). Worth a look at the database container (chunk creation, other containers on the host) before a longer run.

## Pending human browser checks (Tasks 12 to 16)

No browser was available; every page was checked as server-rendered HTML and through the API only.

- **Overview and banner (Task 12):** the banner appears and disappears live as a stop reaches 30 s and ends or is dismissed; kill the WebSocket (restart rca-api) during a stop and see the banner reconcile; replay at 10x shows the duration moving every 5 s, a paused replay keeps it constant; sidebar active states, collapsed-icon tooltips, mobile sheet closing; 390 px layout of banner, notice and recent incidents; dark mode of the destructive alerts and badges; "Couldn't load incidents." with rca-api failing only for incidents.
- **Incident list (Task 13):** a row appears or updates when a stop reaches 30 s, ends or is dismissed, and leaves when it stops matching the filter; click anywhere on a row (except the title text), Tab to a row link and see ring and highlight; hover the title for the tooltip; 390 px (table scrolls sideways, filter links wrap, 44 px targets); dark mode of the badges; restart rca-api mid-session and see the list reconcile.
- **Incident page (Task 14):** tooltips on bands, marks, anomaly and stop shapes; the `<details>` list reads in time order; Dismiss dialog (Tab order, Esc, focus trap, focus back to the button, counter, disabled submit on empty or 501 characters, error with rca-api stopped, 409 from a second tab); after a successful dismiss focus lands on the "Dismissed by" line; live refresh while an incident is open (at most one per 5 s, after a reconnect); flapping bands (hatched look, tooltip), 12-h tick spacing; a replay Execute interval in manual mode paints as Suspended; 390 px (timeline scrolls sideways, 44 px buttons) and dark mode.
- **Alarm journal (Task 15):** "Load older" appends without duplicates and stops at the last page, a second fast click does nothing, stopping rca-api shows the inline error and "Try again" works; keyboard use of the form (Tab, Enter in the text field, Space on the checkbox), selected values after submit, Reset; focus moves to the table when "Load older" disappears; 390 px (form wraps, 44 px controls, table scrolls) and dark mode; the Ignored badge tooltip shows the reason; the 401 message needs an expired session.
- **Trends (Task 16):** bands drawn on the right series and time (the C tag around 12:03 in incident `a05e3208…`) with the legend "Anomaly period"; fixed mode (lines don't move, no stream status line, no range buttons, adding a tag loads it for the same window, URL keeps `from`/`to`, "Back to live" keeps the tags); Brush zoom in both modes; switching 15 min, 1 h, 6 h updates the bands; with several tags each band is outlined and labelled in its own series colour; a new anomaly appears without reload and an ended one stops growing; stop and start rca-api and the bands are re-read; screen reader caption lists the anomalies; 390 px header and dark mode of the band and legend swatch.

## Known limitations

- A stacker that goes quiet during a stop gets its incident about 60 s after its last point (30 s plus the 30-s jitter allowance of its own clock), its resolution 120 s plus the allowance after the stop ended, and a `data_gap` after 300 s plus the allowance. Another stacker's PLC offset does not enter this (the clock counts elapsed time, one step at most 30 s). The incident has the same id and the stop its true start time.
- The catch-up pre-roll (2 h) is a heuristic for "enough running samples": a stacker that runs much less than a third of the time could still restart with other EWMA scores. The anomaly ids are not affected.
- In replay mode the live worker's source clock moves only with events (ticks do not move it), while a recompute also ticks every 5 s of event time through gaps. A gap of more than 30 s in the data of all stackers counts 30 s live and its full length in a recompute, which can change when, not what, a quiet stacker's incident decisions are made. The recording has no such gap. In production (wall clock) both paths see the same elapsed time.
- An alarm that arrives more than 27 min of its stacker's data time after the stop ended is not attached live (the recompute attaches it); the 20-min rule keeps such stamps from existing, as the stacker's clock may lead the gateway by up to 300 s.
- Late alarms carry their own, older timestamp, so the journal lists them at their activation time, not at the top when they arrive. The live journal and timeline frames were not checked for that in a browser.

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
