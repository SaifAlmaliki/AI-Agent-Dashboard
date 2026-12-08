import assert from "node:assert/strict";
import { test } from "node:test";
import {
  JOURNAL_LIMIT,
  JOURNAL_PATH,
  JOURNAL_Q_MAX,
  alarmKey,
  compareTimestamps,
  hasOlderAlarms,
  journalApiParams,
  journalApiQuery,
  mergeAlarmPages,
  parseJournalParams,
  type JournalQuery,
} from "./journal.ts";
import type { JournalAlarm } from "./incidents.ts";

function alarm(over: Partial<JournalAlarm> = {}): JournalAlarm {
  return {
    kind: "alarm",
    event_id: "e1",
    asset_path: "de.sz/cp/stacking/7",
    stacker: 7,
    station: "M",
    alert_number: 12,
    alert_type: "alarm",
    state: "active",
    text: "Door open",
    ignored: false,
    ignore_reason: null,
    source: "replay",
    timestamp: "2026-11-19T10:00:00.000000Z",
    ...over,
  };
}

const DEFAULTS: JournalQuery = { scope: "pilot", station: undefined, type: undefined, q: undefined, showIgnored: true, hours: 24 };

test("no params gives the defaults: pilot stacker, all stations and types, ignored shown, 24 h", () => {
  assert.deepEqual(parseJournalParams({}), DEFAULTS);
});

test("scope=all is kept and scope=anything else falls back to pilot", () => {
  assert.equal(parseJournalParams({ scope: "all" }).scope, "all");
  assert.equal(parseJournalParams({ scope: "7" }).scope, "pilot");
  assert.equal(parseJournalParams({ scope: ["all", "pilot"] }).scope, "all");
});

test("unknown station, type and hours fall back to the defaults", () => {
  const parsed = parseJournalParams({ station: "ZZ", type: "fatal", hours: "9999" });
  assert.equal(parsed.station, undefined);
  assert.equal(parsed.type, undefined);
  assert.equal(parsed.hours, 24);
  assert.deepEqual(
    [parseJournalParams({ station: "K" }).station, parseJournalParams({ type: "warning" }).type, parseJournalParams({ hours: "168" }).hours],
    ["K", "warning", 168],
  );
});

test("ignored=0 hides ignored alarms; a form with the checkbox ticked (ignored=1&ignored=0) shows them", () => {
  assert.equal(parseJournalParams({ ignored: "0" }).showIgnored, false);
  assert.equal(parseJournalParams({ ignored: ["1", "0"] }).showIgnored, true);
  assert.equal(parseJournalParams({ ignored: "1" }).showIgnored, true);
  assert.equal(parseJournalParams({ ignored: "junk" }).showIgnored, true);
  assert.equal(parseJournalParams({}).showIgnored, true);
});

test("q is trimmed, an empty q is dropped and a q over 100 characters is cut", () => {
  assert.equal(parseJournalParams({ q: "  door  " }).q, "door");
  assert.equal(parseJournalParams({ q: "   " }).q, undefined);
  assert.equal(parseJournalParams({ q: "x".repeat(150) }).q, "x".repeat(JOURNAL_Q_MAX));
  assert.equal(JOURNAL_Q_MAX, 100);
  assert.equal(parseJournalParams({ q: "%" }).q, "%");
  const emoji = "x".repeat(JOURNAL_Q_MAX - 1) + "😀😀";
  assert.equal(parseJournalParams({ q: emoji }).q, "x".repeat(JOURNAL_Q_MAX - 1) + "😀");
  assert.equal(Array.from(parseJournalParams({ q: "😀".repeat(150) }).q ?? "").length, JOURNAL_Q_MAX);
});

test("the API query sends stacker only for the pilot scope", () => {
  const pilot = new URLSearchParams(journalApiQuery(DEFAULTS, 7));
  assert.equal(pilot.get("stacker"), "7");
  assert.equal(pilot.get("hours"), "24");
  assert.equal(pilot.get("limit"), String(JOURNAL_LIMIT));
  assert.equal(pilot.get("include_ignored"), "true");
  const all = new URLSearchParams(journalApiQuery({ ...DEFAULTS, scope: "all" }, 7));
  assert.equal(all.has("stacker"), false);
  assert.equal(new URLSearchParams(journalApiQuery(DEFAULTS, undefined)).has("stacker"), false);
});

test("ignored=0 gives include_ignored=false; filters and q are passed on (q URL-encoded)", () => {
  const query = journalApiQuery({ ...DEFAULTS, showIgnored: false, station: "K", type: "warning", q: "50%", hours: 168 }, 7);
  const params = new URLSearchParams(query);
  assert.equal(params.get("include_ignored"), "false");
  assert.equal(params.get("station"), "K");
  assert.equal(params.get("type"), "warning");
  assert.equal(params.get("q"), "50%");
  assert.equal(params.get("hours"), "168");
  assert.ok(query.includes("q=50%25"));
});

test("the before cursor reaches the API unchanged, microseconds included", () => {
  const cursor = "2026-11-19T10:00:00.123456+00:00";
  const params = new URLSearchParams(journalApiQuery(DEFAULTS, 7, cursor));
  assert.equal(params.get("before"), cursor);
  assert.equal(journalApiParams(DEFAULTS, 7, cursor).before, cursor);
  assert.equal(new URLSearchParams(journalApiQuery(DEFAULTS, 7)).has("before"), false);
});

test("alarmKey joins event, number, state and the timestamp as received", () => {
  assert.equal(alarmKey(alarm()), "e1|12|active|2026-11-19T10:00:00.000000Z");
});

test("mergeAlarmPages drops the tie rows the server repeats and keeps newest first", () => {
  const tie = "2026-11-19T10:00:00.000500Z";
  const first = [alarm({ event_id: "a", timestamp: "2026-11-19T10:00:05.000000Z" }), alarm({ event_id: "b", timestamp: tie })];
  const next = [
    alarm({ event_id: "b", timestamp: tie }),
    alarm({ event_id: "c", timestamp: tie }),
    alarm({ event_id: "d", timestamp: "2026-11-19T09:59:59.000000Z" }),
  ];
  const merged = mergeAlarmPages(first, next);
  assert.deepEqual(
    merged.map((a) => a.event_id),
    ["a", "b", "c", "d"],
  );
});

test("mergeAlarmPages keeps rows with equal timestamps in the order received and sorts microseconds, not milliseconds", () => {
  const a = alarm({ event_id: "a", timestamp: "2026-11-19T10:00:00.000100Z" });
  const b = alarm({ event_id: "b", timestamp: "2026-11-19T10:00:00.000900Z" });
  const c = alarm({ event_id: "c", timestamp: "2026-11-19T10:00:00.000100Z" });
  const merged = mergeAlarmPages([a], [b, c]);
  assert.deepEqual(
    merged.map((x) => x.event_id),
    ["b", "a", "c"],
  );
  assert.deepEqual(mergeAlarmPages([], []), []);
});

test("compareTimestamps orders newest first across the +00:00 and Z spellings", () => {
  assert.ok(compareTimestamps("2026-11-19T10:00:01Z", "2026-11-19T10:00:00.999999+00:00") < 0);
  assert.ok(compareTimestamps("2026-11-19T10:00:00.000002Z", "2026-11-19T10:00:00.000001Z") < 0);
  assert.equal(compareTimestamps("2026-11-19T10:00:00.5Z", "2026-11-19T10:00:00.500000+00:00"), 0);
  assert.ok(compareTimestamps("2026-11-19T10:37:39.066000Z", "2026-11-19T10:37:39Z") < 0);
});

test("hasOlderAlarms: a page shorter than the limit is the last one", () => {
  assert.equal(hasOlderAlarms(JOURNAL_LIMIT - 1), false);
  assert.equal(hasOlderAlarms(0), false);
  assert.equal(hasOlderAlarms(JOURNAL_LIMIT), true);
  assert.equal(hasOlderAlarms(JOURNAL_LIMIT + 3), true);
});

test("JOURNAL_PATH is the journal page", () => {
  assert.equal(JOURNAL_PATH, "/dashboard/plant/alarms");
});
