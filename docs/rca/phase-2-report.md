# Phase 2 report: stops, incidents, anomalies

Date: 2026-12-08 · Commits: `44add8a..e3da287` (85 commits, plus the docs commit of the final acceptance; `44add8a` is the last Phase 1 commit). They are, in order:
- the design and plan (`f6622b0`, `4d9348e`, `5375b2c`, `250c328`);
- Tasks 1 to 16 with their review fixes (`df1b512..b949bd5`), and the docs commit `docs(rca): phase 2 complete` (`fafb9dd`);
- Task 18, live/recompute parity and alarm timing, added after the first acceptance run: `a3053d5`, `7848e15`, `5c901c3`, `f1ef6ac`, and the review fixes (ruling P26) `f1faa2c`, `40c2bf8`, `9cb05c8`. `5c901c3` (`fix(rca): ensure live/recompute consistency…`) and `7bf1b2b` (`fix(rca): refine stacker clock usage…`) carry a `fix` prefix but changed **docs only** (CLAUDE.md, design, plan, README); the code of those fixes is in `a3053d5`, `7848e15`, `f1faa2c` and `40c2bf8`;
- the data-access design and plan, written meanwhile and committed on the same branch (`6961f13`, `10a98d0`, `481cfbf`, `dd8058b`, `05948e9`; docs only);
- the final-review fix wave, `9cb05c8..a94efa9` (23 commits, listed under "Final review and fix wave");
- two bugs that the acceptance run on the final head found, both fixed and re-reviewed: the restart regression (P31, `15f7a82`, `5b76b8c`) and a Windows send bug that lost database rows (P32, `5ba9086`); see "Found and fixed in the final acceptance". `d8666d7` and `e3da287` only changed test counts in the service README.

The acceptance and identity sections below are the last full replay run, at `a94efa9` (the code of the fix wave, run on 2026-12-08), plus the restart and recompute checks on the final head `e3da287`. P31 and P32 cannot change a live result, so the live dump of the `a94efa9` replay is the reference for `e3da287`; what the first run found is kept under "Recompute identity".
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
- API: `stops`, `incidents` (list, detail with timeline and a `truncated` flag, `POST .../dismiss`), `anomalies` (hours, or a fixed `start`/`end`), the alarm journal with the ignore list, `detect_last_seen` in `/v1/meta`, `incident` and `anomaly` frames on the WebSocket (stops are not published on the bus; `detect_last_seen` is rca-api's wall time of the last incident, anomaly or live heartbeat message from rca-detect). `openapi.json` and `lib/rca/api-types.ts` regenerated.

**Next.js**
- Priority-stop banner and "Detection paused" notice on the overview; five latest incidents on the stacker page.
- `/dashboard/plant/incidents` (filters, live updates) and `/dashboard/plant/incidents/[id]` (SVG timeline per station with PackML bands, alarms, anomalies and stops; accessible list; "Show ignored" and "Show info"; Dismiss with a reason).
- `/dashboard/plant/alarms`: alarm journal (filters, ignored alarms shown with their reason, "Load older").
- Trends: anomaly bands per series, live updates from the stream, and a fixed incident window (`from`/`to`) with "Back to live".
- BFF allowlist gained `stops`, `incidents`, `anomalies` and one POST (`incidents/<uuid>/dismiss`, JSON up to 2 KB, read with a byte cap, refused with 403 when the `Origin` header is not this site). Shared hooks `use-source-now`, `use-incident-list`, `PlantMetaProvider`; one browser read of the BFF, `getBffJson` (`lib/rca/bff.ts`).

**Infrastructure and docs**: `rca-detect` service in `docker-compose.yml`, env examples, `scripts/dev-replay.ps1 -Speed`, README and CLAUDE.md file map.

## How to run it

1. Same as Phase 1: `scripts\dev-replay.ps1` (Windows; do not redirect its output with `2>&1` in Windows PowerShell 5) starts db, mosquitto, migrate, rca-api, ingest-mqtt, rca-detect and then the replay. The replay of the 19 Nov recording takes about 50 minutes at 10x.
2. Reset only the plant data (Windows; `make` is not needed): `docker compose stop rca-detect rca-api`, `TRUNCATE twin.tag_points, twin.alarm_events, twin.mode_events, twin.tag_names, twin.stops, twin.incidents, twin.anomalies`, `docker compose start rca-detect rca-api`. Never `docker compose down -v`.
3. Recompute one stacker: `docker compose stop rca-detect`, `docker compose run --rm -T rca-detect python -m rca.workers.detect recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`, `docker compose start rca-detect` (details in the service README).
4. Next.js as in Phase 1. Pages: Plant overview, Incidents, Alarm journal, Live trends in the sidebar.

## Test results (2026-12-08)

At `b949bd5` (Task 17), `7848e15` (Task 18), `40c2bf8` (after the review fixes; Python only, the Next.js side was not touched, so its numbers are those of `b949bd5`) `a94efa9` (the head after the final fix wave) and `e3da287` (the final head):

| Check | `b949bd5` | `7848e15` | `40c2bf8` | `a94efa9` | `e3da287` (final) |
| --- | --- | --- | --- | --- | --- |
| `uv run ruff check src tests` | All checks passed | All checks passed | All checks passed | All checks passed | All checks passed |
| `uv run pytest -q` (unit, test containers configured) | 763 passed, 1 skipped (a simulator test that needs `RCA_TEST_OPCUA_ENDPOINT`), 70 deselected | 785 passed, 1 skipped, 71 deselected | 798 passed, 1 skipped, 71 deselected | 819 passed, 1 skipped, 75 deselected | **832 passed, 1 skipped**, 79 deselected (run again for this report). Without the test-container variables set in the shell, the same run shows 4 skipped (the three tests that need the test broker and the simulator test) |
| `uv run pytest -m integration -q` (test DB, test broker) | 74 passed with the OPC UA simulator; without it 70 passed, 1 skipped | 71 passed, 1 skipped (no simulator endpoint set) | 71 passed, 1 skipped (the two test containers had been removed and were recreated as the README says) | 78 passed, 1 skipped | **79 passed, 1 skipped** (no simulator endpoint set; run again for this report, with the test DB and the test broker). The first run on `a94efa9` failed `test_points_without_a_limit_return_every_row_past_the_default_cap` about once in four runs: the P32 Windows send bug, fixed in `5ba9086`; 10 runs of that test on `e3da287` all passed |
| `npm test` | 177 tests, 177 pass, 0 fail | not re-run (no change) | not re-run | 204 tests, 204 pass, 0 fail | **204 tests, 204 pass, 0 fail** (run again for this report) |
| `npx tsc --noEmit` | no errors | not re-run (no change) | not re-run | no errors (fix wave reports B and C) | not re-run (no Next.js change since) |
| `npm run build` | succeeded; `/dashboard/plant`, `incidents`, `incidents/[id]`, `alarms`, `stackers/[stacker]`, `trends` are dynamic | not re-run (no change) | not re-run | succeeded (fix wave reports B and C) | not re-run (no Next.js change since) |

Phase 1 ended at 370 unit and 34 integration Python tests and 75 Node tests.

## Acceptance on the 19 Nov replay

Run four times: at `b949bd5` (Task 17), at `7848e15` (after Task 18), at `40c2bf8` (after the review fixes) and at `a94efa9` (after the final fix wave, 2026-12-08, 11:40 to 12:32 UTC). Each time: reset
(README steps), then `scripts\dev-replay.ps1 -Speed 10` with `TWIN_SOURCE_MODE=replay` and the default template. All four replays sent 720,776
messages and exited (`replay_done`) after 51 minutes. **The recording covers 06:11 to 12:23 UTC on 19 Nov, not a whole
day**, so the replay is shorter than the 2.4 h I planned for. Nothing was skipped or sped up. The numbers below are from the last run (`a94efa9`); the other three
had the same counts, and the last three the same rows (file hashes of the dumps are equal). The `a94efa9` run's `rca-detect` log has no warning or error line, `event_errors` 0, `write_dropped` 0, 0 `write_retry`; `ingest-mqtt` has no `TimeoutError`. The `40c2bf8` run had 11 `write_retry` warnings (9 incident, 2 stop writes) in the first 17 minutes: a 10-s database timeout, retried at once, with `ingest-mqtt` logging the same `TimeoutError` in the same seconds, so the database stalled, not rca-detect. It did not come back in the last run, and I still have no cause (open decision 5).

**The final head `e3da287` was not replayed again.** The two code changes after `a94efa9` (P31, restart and recompute only; P32, a fix for the Windows host's socket transport that the containers do not run) cannot change what the live path writes, so the live dump of the `a94efa9` replay is the reference for the identity checks on `e3da287` (below). Its hashes (stops, incidents, anomalies) are equal to those of the live dump at `40c2bf8`.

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

### The final head `e3da287`: identical, also after a restart (2026-12-08)

Same dump method as below (`psql -At`, every column of `twin.stops`, `twin.incidents` without row stamps, `twin.anomalies`), each time compared with the live dump of the `a94efa9` replay (52 stops, 10 incidents, 96 anomalies):

| Step | Command | Result |
| --- | --- | --- |
| rebuild and recreate | `docker compose up -d --build rca-api ingest-mqtt rca-detect`; the catch-up replays 68,459 events (it was 67,921; the start now snaps back, see P31) and also repaired the bad incident row that the `a94efa9` restart had left in the database | stops, incidents, anomalies byte-identical |
| restart | `docker compose restart rca-detect` (68,459 events) | byte-identical |
| recompute | `docker compose stop rca-detect`, `recompute --stacker 7 --from 2026-11-19T00:00:00Z --to 2026-11-20T00:00:00Z`: `stops=52 short=19 incidents=10 anomalies=96 dismissals_kept=0 dismissals_dropped=0 event_errors=0` | byte-identical |
| start and catch-up | `docker compose start rca-detect` (68,459 events) | byte-identical |

Incident `9705b037…` is back to one stop, 11:53:12 to 11:57:03, downtime 231.0 s. Open incident downtime, stops and the 96 anomaly ids are as before.

### Found and fixed in the final acceptance (P31, P32)

The acceptance run on `a94efa9` found two bugs. Neither showed in the unit suite or in the four reviews; both are fixed, with tests, and re-reviewed clean. Root causes: `.superpowers/sdd/phase-2-plan/debug-restart-regression.md`.

1. **A restart rewrote one incident (P31, `15f7a82`, `5b76b8c`).** After `docker compose restart rca-detect` incident `9705b037…` ended before it started (`ended_at` 09:54:07, stop count 2, downtime 273 s instead of 231 s); stops and anomalies were identical. At `40c2bf8` the restart was identical. Cause: the catch-up starts 2 h before its emit window, here inside the stored stop 09:51:48 to 09:54:07 of an earlier incident. The detector re-derived a truncated copy of it with another id, and the incident builder, which holds the seeded later incident `9705b037` as its latest group, let that stop join it (`_joinable` had no lower bound). Until the final fix wave a timer threw the group away before it was written; removing the timer (P27-A5) exposed the old gap. Fix: (a) a stop that started before the end of the latest incident is never its continuation; (b) the catch-up and the recompute move their replay start back to the start of a stored stop that spans it, so every replayed stop has its stored id (the pre-roll is then 2 h or a little more; 68,459 events here); (c) the builder orders a group's stops by start time. Tests: builder unit tests, catch-up and recompute tests with a start inside a stop, a derived-store contract test.
2. **A Windows send bug lost database rows (P32, `5ba9086`).** `test_points_without_a_limit_return_every_row_past_the_default_cap` failed about once in four runs: 222 or 444 contiguous rows (whole 32-KB asyncpg packets) were missing after one 10,003-row write, with no error. Cause: on Windows the workers and the tests use asyncio's selector loop (aiomqtt needs it). Without `sendmsg` its socket transport removes the first buffer from its queue before `send()` and loses it when the socket is full (CPython 3.13 and 3.14; fixed in 3.15). **The compose containers (Linux) are not affected**; a worker or the replay tool started directly on a Windows host was. Fix: `rca.workers.runtime.use_windows_selector_loop()` replaces that one method, only where its source hash matches the version that was checked (CPython 3.13.1 and 3.14.6; elsewhere it logs `selector_send_fix_skipped`); workers, replay tool and tests call it. README section "Running the Python processes natively on Windows". The replay itself ran in containers; its stored rows (tag_points 240,066, alarm_events 61,604, mode_events 822) are not affected.

### After Task 18 and the review fixes (at `40c2bf8`): identical, also after a restart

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
- **Late alarms (your decision):** an alarm keeps its own timestamp when it is at most 20 min older than the gateway time (`ALARM_LATE_MAX_S` = 1200); one further ahead than the existing 300 s, or older than 20 min, gets the gateway time. Tag points, modes and counters keep the 300-s rule. A late alarm attaches to every stop by its timestamp for 27 min of its stacker's data time after the stop ended (`LATE_ALARM_WINDOW` = `ALARM_LATE_MAX_S` + 300 s skew + 120 s lookback = 1,620 s; the constants live in `core/clock.py`) and revises the stop and its incident, also a resolved one (title, `first_alarm`, `alarm_count`); rca-detect writes and publishes the revised rows. The incident builder forgets an incident only when the stop detector has released all of its stops at the end of that window (see the fix wave, P27-A5). On 19 Nov the first sighting of every stacker-7 alarm came within 955 s, and the stored table has the same 1,238 distinct activations as the file, so none fell back to the gateway time. Design §4.1, "Alarm timing".
- **`alarm_count` (your decision):** distinct activations, `(alert_number, alarm timestamp)` of an active alarm; a re-report with a new `event_id` counts once (the journal still shows every stored message). On the recording, 5,796 messages are 1,238 distinct activations; the pipeline's duplicate counter now reads 4,558.

## Final review and fix wave

After Task 18 four Opus reviewers read the whole phase (range `44add8a..9cb05c8`, split into detection, API, web and docs). They found 3 + 1 + 2 + 2 Important points and about 30 minors; the controller ruled every Important and every deferred minor of the ledger into one fix wave (`9cb05c8..a94efa9`, 23 commits). The re-reviews of the web area, the API area and the first two rounds of the detection area came back clean (the re-review found one new minor in detection, which became P27-A6); the re-review of the detection area's third round (`871506b`, `a94efa9`) came back clean too. The acceptance run on that code then found the two bugs described under "Found and fixed in the final acceptance" (P31, P32; re-reviewed clean). Reports: `.superpowers/sdd/phase-2-plan/final-fix-{A,B,C}-report.md`; the list of rulings (P27 to P30) is `final-fix-wave.md` in the same folder.

| Area | Commits | What changed |
| --- | --- | --- |
| Detection and workers (P27) | `cb0cb50`, `168d868`, `f18aae0`, `9dc0727`, `f3bed53`, `852e383`, `871506b`, `a94efa9` | see below |
| API and stores (P28) | `9a0e19e`, `048fd32`, `61de3e2`, `edb5680`, `c93f51b`, `f277684` | incident detail never cuts silently; one builders module for the tests; small API cleanups |
| Web (P29) | `cb235b2`, `2bd3917`, `86cbb42`, `4185c57`, `2895cfa`, `82205e9`, `9df2bcf`, `6d8a514`, `185e208` | banner always mounted, one BFF reader, dismiss hardening, replay-consistent freshness |
| Docs (P30) | `78a0aac` | this report, design, plan, PLAN.md, CLAUDE.md, READMEs |
| Found in acceptance (P31, P32) | `15f7a82`, `5ba9086`, `5b76b8c`; test counts in `d8666d7`, `e3da287` | restart regression and Windows send bug (see above) |

**Detection and workers**
- **A stop revision never drops an incident link (P27-A1).** The stop upsert keeps the stored `incident_id` when the new row has none (`COALESCE`), in both stores. The cause was a late alarm that revised a stop after the builder had forgotten its incident: the revision came from the detector alone, without a link, and the old upsert wrote NULL.
- **One expiry for stops and incidents (P27-A5).** The builder no longer has its own 1,740-s timer. `StopDetector.take_released()` hands out a stop once its late-alarm window has passed (stacker data time `ended_at + 1,620 s`); the pipeline passes it to `IncidentBuilder.release`, and the builder forgets a group (and its dismissal) when all its stops are released. So a late alarm after a quiet stretch revises the incident like a recompute does. The release runs after the builder's tick, so an ended group is resolved before it is forgotten (P27-A6); the COALESCE of A1 stays as a second line of defence.
- **`incident_merge_s` must be below `LATE_ALARM_WINDOW` (1,620 s)** (`StackerTemplate` validator, P27-A6). `ALARM_LOOKBACK`, `LATE_ALARM_REACH` (`ALARM_LATE_MAX` + `MAX_SKEW` = 1,500 s) and `LATE_ALARM_WINDOW` moved to `core/clock.py`.
- **Skew-aware catch-up and heal (P27-A2, A3).** Catch-up and a gap heal read events up to `now + MAX_SKEW` (300 s), not `now`: a stacker's clock may lead the gateway. A heal starts `LATE_ALARM_REACH` (1,500 s) before the outage; the catch-up emit window starts at `min(latest stop start − 10 min, last event − 1,740 s)`, so a late alarm stored for a stop before the latest one is applied. The last-event time that anchors a heal follows RCA-scope events only (`DetectPipeline.scoped_time`).
- **No ticking while blind (P27-A4).** The 5-s ticker (and the dismissal refresh) pauses while the bus is disconnected or a gap heal is pending, so an rca-detect bus outage cannot set a sticky `data_gap` or split anomalies that a recompute would not.
- **Clean-up.** Dead production API removed (`seed_open_stop`, `StopDetector.seed_open`/`open_stop`, `merge_candidate`, the builder's `_seen`); one worker shutdown (`workers/runtime.py::shut_down`, `DRAIN_TIMEOUT_S`, `WRITE_TIMEOUT_S`); one `MICROSECOND` (`ingest/store.py`); `assert_never` in `to_stream_message`; ignore patterns compile with `DOTALL` in both engines, so a `.` also matches a line break inside the text.

**API and stores**
- **Incident detail never cuts silently (P28-B1).** Alarms and anomalies are read oldest first with one row more than the cap (5,000 and 1,000), so a cut drops the end of a long window, never the lead-up; PackML state and mode points are read without a cap (a 4-hour window holds about 4,100 state points for the whole fleet in the dev data), so the lane always ends on the true last state. `IncidentDetail.truncated` is true when one of the two capped reads exceeded its cap; the incident page shows a short note. The state a window starts with is looked up `RETENTION_DAYS` back (`latest_point_before(…, lookback)`; the caller passes the setting), so it cannot scan to the epoch.
- Smaller: PackML timeline values go through `state.as_int` (NaN, inf and 2.5 are skipped instead of a 500); `JournalHours` for the alarm routes; a flapping band under a minute shows `HH:MM:SS`; the test builders of the events, stacker events and store contract are one module (`tests/fixtures/builders.py`, one epoch 2026-11-19 12:00 UTC).
- `GET /v1/stops` keeps the rule "stops that **started** in the window" (the incident and anomaly routes list what **overlaps** it). Recompute's seed lookup reads stops by start time, so an overlap rule there would change which incidents get seeded; documented on the route and `DerivedStore.stops`.

**Web**
- **The overview banner is always mounted (P29-C1).** The plan said not to mount it after a failed first read; that wording is overruled. `PriorityStopBanner` takes `initial` (empty after a failed read) and shows "Couldn't load incidents." only until the first stream re-read works, so a failed first read heals.
- **One `getBffJson` (P29-C2)** for the polled hook, the incident list, the trends view and the journal; a refused request keeps its status, a body that is not JSON is 502, a network error or abort is 0.
- **BFF dismiss:** a byte-capped reader (413 also for a chunked body), an `Origin` check (403 when the header is present and is not this site, or its `X-Forwarded-Host`/`-Proto`; no Origin passes). All of it is `prepareDismiss`, tested with real `Request` objects.
- **Replay-consistent clocks:** the stacker grid and station list read the provider's source clock (`PlantMetaProvider`), `useSourceNow` has no one-frame jump after a meta poll, `lagged` reconnects back off (1 s doubling to 30 s).
- **Incident page:** the live refresh pauses while the dismiss dialog is open (a 409 shows the conflict text, closing focuses the "Dismissed by" note); the legend lists Warning, Info and "No data"; unknown incident ids show the not-found page with its own title; titles, status labels and range labels come from `copy.ts`; one 30-day constant (`lib/rca/ranges.ts`, 720 h); live anomaly frames outside the window are pruned.

**Settled decisions**
- **`RETENTION_DAYS` is 30** (set by the owner in `services/rca-service/.env` on 2026-12-08; the example, the code default, the README and migration fallback already said 30). The old open decision 5 ("14 here, 30 in the example") is closed.
- **Late-alarm rule:** an alarm keeps its own timestamp up to 20 min older than the gateway time; a stop stays open to late alarms for 27 min of its stacker's data time; the builder's expiry follows the detector's release (above).
- **`alarm_count` counts distinct activations**, `(alert_number, alarm timestamp)` per stop.
- **One naming style for the whole API (user, `05948e9`):** camelCase JSON fields and query parameters, kebab-case path segments, snake_case only in SQL. The plant API moves to it in Task 17 of the data-access plan; Phase 2's API and generated types are still snake_case.
- **Next step: the data-access plan** ([`docs/superpowers/plans/2026-12-08-fastapi-data-access.md`](../superpowers/plans/2026-12-08-fastapi-data-access.md), 20 tasks; design [`docs/superpowers/specs/2026-12-08-fastapi-data-access-design.md`](../superpowers/specs/2026-12-08-fastapi-data-access-design.md)). It runs after Phase 2 and before Phase 5: FastAPI becomes the only database client, with one credential `blyzk_api`, the roles operator, engineer and admin, and a local job runner. It supersedes the open question about the repo `.env` `DATABASE_URL`.

**Database lost on 2026-12-08.** At about 10:07 local time Docker events show every container of this project, the two test containers and one container of another project removed, and at 10:08 nine volumes removed, among them `ai-agentic-dashboard_blyzk-db` (the replay data and the local dev admin). The evidence says an external cleanup, not a command of this repository's agents (they never run `down -v`); the user was asked whether they ran one. The stack was recreated empty at 10:15 and restored by replaying the recording again (and recreating the dev admin). After this wave the restored database holds 52 stops, 10 incidents and 96 anomalies, the numbers of the acceptance run; I only counted rows (no dump comparison) and did not check which image build produced them. The acceptance run at `a94efa9` and the identity checks at `e3da287` (above) were done on the restored database, after a new reset and replay.

## Open decisions for you

1. **Ignore-list review.** The `alarm_ignore` list in `config/stacker.yaml` was built from the data (it hides "duplex detection not enabled", camera and similar info prompts). A PowerCo engineer should confirm it, because ignored alarms also leave `first_alarm` and `alarm_count`. "Show ignored" in the journal and on the incident page makes every ignored alarm visible with its reason.
2. **Anomaly defaults and the product question** (one drift, two anomalies; see above). Defaults: z-score window 30 min, 60 samples, |z| ≥ 4 for 3 samples; EWMA α 0.05, 4σ for 3 samples, `min_std` 0.01, re-baseline after 30 min flagged. 88 of the 96 anomalies are EWMA flags on the three separator-tension tags, so the thresholds are worth a look with an engineer before they drive RCA in Phase 4.
3. **Chart palette** (still open from Phase 1): the five theme chart colours are all blue.
4. **Repo `.env`** (user item): the root `DATABASE_URL` points at CloudHike, not at the local compose database. The plant page checks above overrode it in the process. The data-access plan makes this moot (Next.js stops reading the database; Task 19 deletes `DATABASE_URL`); until it runs, say whether the CloudHike URL is still meant for the app tables.
5. **Database write timeouts (open, cause unknown).** In two of the four replays (not in the first and the last) `rca-detect` and `ingest-mqtt` logged `write_retry` with `TimeoutError` (10-s write timeout) in the first minutes, in the same seconds, so the database stalled for more than 10 s; every write succeeded on retry and nothing was dropped. Not seen in the first replay and not related to the Task 18 code (the write path did not change). Worth a look at the database container (chunk creation, other containers on the host) before a longer run.
6. **Database volume loss (user item).** Did you or a clean-up tool remove the Docker volumes on 2026-12-08 at about 10:08 (see "Final review and fix wave")? The evidence says it was not an agent of this repository. What was lost is the replay data and the local dev admin; both were rebuilt (the volume holds the app tables too, which is why the READMEs warn against removing it).
7. **Engineer question: re-reports older than 20 min.** A re-report of an alarm activation that is more than 1,200 s older than its gateway time gets the gateway time, so it counts as a new activation. Should such re-reports be dropped instead? The 19 Nov recording has none (the first sighting of every alarm came within 955 s), but a second run may.

Also open, but a follow-up and not a decision: persist the anomaly engines' state or count the pre-roll in running samples, so a restart needs no 2-h time-based pre-roll (see "Known limitations").

## Pending human browser checks (Tasks 12 to 16 and the fix wave)

No browser was available; every page was checked as server-rendered HTML and through the API only.

- **Overview and banner (Task 12):** the banner appears and disappears live as a stop reaches 30 s and ends or is dismissed; kill the WebSocket (restart rca-api) during a stop and see the banner reconcile; replay at 10x shows the duration moving every 5 s, a paused replay keeps it constant; sidebar active states, collapsed-icon tooltips, mobile sheet closing; 390 px layout of banner, notice and recent incidents; dark mode of the destructive alerts and badges; "Couldn't load incidents." with rca-api failing only for incidents.
- **Incident list (Task 13):** a row appears or updates when a stop reaches 30 s, ends or is dismissed, and leaves when it stops matching the filter; click anywhere on a row (except the title text), Tab to a row link and see ring and highlight; hover the title for the tooltip; 390 px (table scrolls sideways, filter links wrap, 44 px targets); dark mode of the badges; restart rca-api mid-session and see the list reconcile.
- **Incident page (Task 14):** tooltips on bands, marks, anomaly and stop shapes; the `<details>` list reads in time order; Dismiss dialog (Tab order, Esc, focus trap, focus back to the button, counter, disabled submit on empty or 501 characters, error with rca-api stopped, 409 from a second tab); after a successful dismiss focus lands on the "Dismissed by" line; live refresh while an incident is open (at most one per 5 s, after a reconnect); flapping bands (hatched look, tooltip), 12-h tick spacing; a replay Execute interval in manual mode paints as Suspended; 390 px (timeline scrolls sideways, 44 px buttons) and dark mode.
- **Alarm journal (Task 15):** "Load older" appends without duplicates and stops at the last page, a second fast click does nothing, stopping rca-api shows the inline error and "Try again" works; keyboard use of the form (Tab, Enter in the text field, Space on the checkbox), selected values after submit, Reset; focus moves to the table when "Load older" disappears; 390 px (form wraps, 44 px controls, table scrolls) and dark mode; the Ignored badge tooltip shows the reason; the 401 message needs an expired session.
- **Trends (Task 16):** bands drawn on the right series and time (the C tag around 12:03 in incident `a05e3208…`) with the legend "Anomaly period"; fixed mode (lines don't move, no stream status line, no range buttons, adding a tag loads it for the same window, URL keeps `from`/`to`, "Back to live" keeps the tags); Brush zoom in both modes; switching 15 min, 1 h, 6 h updates the bands; with several tags each band is outlined and labelled in its own series colour; a new anomaly appears without reload and an ended one stops growing; stop and start rca-api and the bands are re-read; screen reader caption lists the anomalies; 390 px header and dark mode of the band and legend swatch; after a long session the "anomaly list is full" note does not appear spuriously (live frames outside the window are pruned).
- **Fix wave, web (area C report, none of it seen in a browser):** (1) the overview with rca-api's incidents endpoint failing at render shows "Couldn't load incidents.", which disappears and leaves a working banner after the first stream `hello`; (2) the dismiss dialog: open it, dismiss the same incident from a second tab, and see that the page does not change under the dialog, that submit shows "Someone already dismissed…", and that closing moves focus to the "Dismissed by" note (a normal dismiss focuses it too); (3) a replay overview: "5 s ago" on the grid and "Last seen" on the stacker page follow the replay time and durations do not jump after each meta poll; (4) a `lagged` storm backs off (unit-tested, hard to trigger by hand); (5) the incident page legend shows the Warning, Info and "No data" swatches in light and dark mode.
- **Fix wave, API (area B report):** the "timeline was cut" note on the incident page was not page-checked: the running rca-api container served the old schema (the page treats a missing flag as not truncated). Rebuild rca-api after the replay has finished, then open an incident with more than 5,000 alarms in its window (or lower the cap in a test run) and check the note.

## Known limitations

- A stacker that goes quiet during a stop gets its incident about 60 s after its last point (30 s plus the 30-s jitter allowance of its own clock), its resolution 120 s plus the allowance after the stop ended, and a `data_gap` after 300 s plus the allowance. Another stacker's PLC offset does not enter this (the clock counts elapsed time, one step at most 30 s). The incident has the same id and the stop its true start time.
- The catch-up pre-roll (2 h, moved back to the start of a stored stop that spans it; the recompute does the same) is a heuristic for "enough running samples": a stacker that runs much less than a third of the time could still restart with other EWMA scores. The anomaly ids are not affected.
- In replay mode the live worker's source clock moves only with events (ticks do not move it), while a recompute also ticks every 5 s of event time through gaps. A gap in the data of all stackers counts 30 s live (one step of the clock) and its full length in a recompute. Up to about 330 s (the 300-s `data_gap` limit plus the 30-s allowance) that changes only *when* a quiet stacker's incident decisions are made; a longer gap can change *what*, for example a `data_gap` flag on a stop that is open during the gap, which only the recompute sets. The recording has no such gap. In production (wall clock) both paths see the same elapsed time.
- An alarm that arrives more than 27 min of its stacker's data time after the stop ended is not attached live (the recompute attaches it); the 20-min rule keeps such stamps from existing, as the stacker's clock may lead the gateway by up to 300 s. A re-report of an activation older than 1,200 s gets the gateway time and counts as a new activation (open decision 7).
- **Native Windows runs depend on a CPython shim (P32).** The send fix replaces one private method of asyncio's selector transport and applies only to the CPython versions whose source was checked (3.13.1, 3.14.6); on another version it logs `selector_send_fix_skipped` and a large database write could lose rows again. The containers are not affected.
- **Memory of the builder:** it forgets an incident (and its dismissal) when the detector has released all of its stops, i.e. 1,620 s of the stacker's data time after the last stop ended, so memory is bounded by the incidents that have a stop in the last 27 min of a stacker's data. A stop that was seeded from the store and that the replay never re-derives is never released; its (few) groups stay for the life of the process.
- **The ticker waits for the bus.** While rca-detect's bus connection is down, or a gap heal is pending, it does not tick (so a bus outage cannot create a `data_gap`). If the bus never connects (`detect_bus_not_connected`), the ticker never runs; live detection is blind then anyway.
- **Bounds that follow the skew rules:** a catch-up or heal reads up to `now + 300 s`; a heal starts 1,500 s before the outage; `incident_merge_s` must stay below 1,620 s (the template refuses a larger value).
- **Recompute assumes no dismissals while it runs.** It reads the dismissals and deletes the rows in separate transactions (a transaction cannot span the replay), so a dismissal made between the two is lost with the deleted row, and one attempted while the rows are gone gets a 404. Run it with rca-detect stopped, at a quiet time. A recompute of a stacker that is still silent ticks only to its last event, not to the end of the range.
- Anomaly-engine state is not persisted (a restart rebuilds it from the 2-h pre-roll), and a cross-message tie can still revise `packml_mode` at a stop's start: a mode point stamped at `started_at` that arrives in a later message than the state point.
- Late alarms carry their own, older timestamp, so the journal lists them at their activation time, not at the top when they arrive. The live journal and timeline frames were not checked for that in a browser.

- Headless page checks only (above). Stream frames (`incident`, `anomaly`) and reconnect behaviour of the new pages are covered by unit tests, types and server HTML, not by a browser.
- Dismiss has no roles until Phase 5: any signed-in user can dismiss, with their name stored. Dismissal races rca-detect: `rca-detect` learns about new dismissals on its 5-s tick. For up to 5 s after a dismissal its builder still treats the incident as open, so the frame it publishes can say `open` or `resolved`, and a stop that starts in that window can still join it. The store never overwrites a dismissal (the upsert keeps who, why and when), and the next tick corrects the builder.
- Only stacker 7 is analysed. Detection and the journal exist for the replay only; the live broker was never connected.
- EWMA is a level-shift detector: slow drift is not flagged (ledger ruling P8), and a permanent level change shows as one anomaly of at most 30 minutes (P9). A short stop inside that 30 minutes can open a second one.
- Incidents chain: a run of stops each within 120 s of the previous one is one growing incident (the 14-stop, 1 h 49 min one above).
- The incident page is heavy for noisy incidents (0.9 MB for the 14-stop incident, 3 MB with ignored and info alarms, one earlier noisy incident had 2,025 PackML flaps). Bands are merged, but alarms still appear twice (SVG and list).
- `/v1/alarms` caps `hours` at 168 although retention keeps 30 days (plan, Task 15).
- "Detection paused" compares `detect_last_seen` with the **browser's** wall clock and also shows during a long start-up catch-up (ruling P13); the second is accurate (not detecting live yet), the first goes wrong when the browser's clock is off. A server wall time in `/v1/meta` is in the data-access plan (Task 17). While the broker is down the ticker is paused and the heartbeats (they go through the same broker) stop too, so the notice shows. If only rca-detect's own subscription is down, its heartbeats still reach rca-api, so the notice does **not** show although the ticks are paused and nothing is detected live: that is the real gap here (the heartbeat does not say whether the worker is detecting).
- After a missed stream frame the banner and lists reconcile on the next `hello`. The incident list and the banner re-read on every `hello`, the first one included; the incident page and the trends bands re-read on every `hello` after the first (the page was just rendered), so a frame lost between that render and the first `hello` shows after the next reconnect or reload (ruling P16). A `lagged` reconnect storm backs off up to 30 s, and the tiles can show "No data" briefly meanwhile.
- **A cut incident timeline is flagged, not complete.** The incident page reads the alarms (all of them, ignored and info included) up to 5,000 and the anomalies up to 1,000, **oldest first**, and says so when it cut (`truncated`). Two consequences: a very long open incident loses its newest alarms and anomalies (a "keep both ends" read is a follow-up), and hidden info or ignored alarms count against the cap, so the note can appear when the visible list is shorter than 5,000.
- `GET /v1/stops` lists stops that started in the window; an incident or anomaly that began before it and still runs is listed by `/incidents` and `/anomalies`. A route-only overlap read is a data-access follow-up (recompute's seed lookup needs the start rule).
- The state a timeline starts with is looked up `RETENTION_DAYS` back; a PackML state older than that gives an empty lane start (the data is gone anyway).
- The store contract and API tests use a fixed epoch (2026-11-19 12:00 UTC), so they do not depend on the wall clock; a retention job run against that data with a wall-clock "now" would delete it, so integration tests must not start one on it.
- A deployment behind a TLS reverse proxy must pass `X-Forwarded-Proto` and `X-Forwarded-Host` (the public scheme and host) to Next.js: the dismiss route compares the browser's `Origin` with this site's own origin and answers 403 otherwise.
- Still open for the data-access plan (Task 17): the stream token is accepted as a bearer token on the dismiss route (it needs its own audience); one shared stream provider per page instead of two WebSockets on the overview (grid and banner); a server wall time for "Detection paused". A Phase 2 limitation that is not in a plan task: every incident filter click remounts the list and opens another WebSocket. Known, not planned: the incident detail's reads use 7 connections of the pool at once, the "next event" query uses `split_part`, and the journal reads every alarm that shares the timestamp of a page's last row up to 10,000, beyond which it logs `journal_ties_truncated` and cuts.
- Minor web caveats: `sourceNowMs` falls back to the browser clock when no value is readable (a hydration mismatch risk, cosmetic); a stretched link needs Safari 14; the journal's "Show ignored" checkbox cannot be toggled before hydration (its value still submits).
- Deferred review minors are listed in `.superpowers/sdd/phase-2-plan/progress.md` (ledger); none block use.
- Replay data ends at 12:23:44; the open incident stays open and its downtime stops growing with the source clock.
