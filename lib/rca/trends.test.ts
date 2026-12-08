import assert from "node:assert/strict";
import { test } from "node:test";
import {
  ANOMALY_LIMIT,
  LIVE_BUCKET_MS,
  MAX_POINTS_PER_SERIES,
  RANGE_MS,
  anomalyBandsFor,
  anomalyParams,
  anomalyQuery,
  applyLive,
  bandsSummary,
  defaultSelection,
  groupByAsset,
  inRcaScope,
  liveWindowEnd,
  livePoints,
  mergeRows,
  normalizeSeries,
  parseFixedWindow,
  parseRange,
  parseSelection,
  seriesLabel,
  splitKey,
  stackerOf,
  stackerPath,
  trendsQuery,
  pruneAnomalies,
  upsertAnomaly,
  windowBounds,
  type Points,
} from "./trends.ts";
import type { Anomaly } from "./incidents.ts";

const A = "de.sz/cp/stacking/7/E";
const C = "de.sz/cp/stacking/7/C";

test("parseRange accepts the three ranges and falls back to 1 h", () => {
  assert.equal(parseRange("15m"), "15m");
  assert.equal(parseRange("6h"), "6h");
  assert.equal(parseRange("1h"), "1h");
  assert.equal(parseRange("2h"), "1h");
  assert.equal(parseRange(undefined), "1h");
  assert.equal(RANGE_MS["15m"], 900_000);
});

test("splitKey reads asset and tag, and refuses anything else", () => {
  assert.deepEqual(splitKey(`${A}|e_tension`), { asset: A, tag: "e_tension" });
  assert.equal(splitKey("no-separator"), null);
  assert.equal(splitKey("|tag"), null);
  assert.equal(splitKey(`${A}|`), null);
});

test("parseSelection: absent means default, empty means none, repeats and bad keys go, the cap holds", () => {
  assert.equal(parseSelection(undefined), null);
  assert.deepEqual(parseSelection(""), []);
  assert.deepEqual(parseSelection(`${A}|a,${A}|a,bad,${C}|b`), [`${A}|a`, `${C}|b`]);
  const eleven = Array.from({ length: 11 }, (_, i) => `${A}|t${i}`).join(",");
  const parsed = parseSelection(eleven);
  assert.equal(parsed?.length, 10);
  assert.equal(parsed?.[9], `${A}|t9`);
});

test("trendsQuery round-trips through URLSearchParams", () => {
  const keys = [`${A}|e_stacking_separator_tension`, `${C}|c_stacking_separator_tension`];
  const query = trendsQuery({ asset: "de.sz/cp/stacking/7", keys, range: "6h" });
  const params = new URLSearchParams(query);
  assert.equal(params.get("asset"), "de.sz/cp/stacking/7");
  assert.equal(params.get("range"), "6h");
  assert.deepEqual(parseSelection(params.get("tags") ?? undefined), keys);
  assert.ok(!query.includes("|"), "keys are percent-encoded");
});

test("trendsQuery keeps from and to, and leaves range out when none is given", () => {
  const from = "2026-11-19T11:50:00+00:00";
  const to = "2026-11-19T12:20:00+00:00";
  const query = trendsQuery({ asset: "de.sz/cp/stacking/7", keys: [`${A}|a`], from, to });
  const params = new URLSearchParams(query);
  assert.equal(params.get("from"), from);
  assert.equal(params.get("to"), to);
  assert.equal(params.has("range"), false);
  assert.deepEqual(parseSelection(params.get("tags") ?? undefined), [`${A}|a`]);
  const plain = new URLSearchParams(trendsQuery({ asset: "x/y", keys: [], range: "15m" }));
  assert.equal(plain.get("range"), "15m");
  assert.equal(plain.has("from"), false);
  assert.equal(plain.has("to"), false);
});

test("trendsQuery keeps an empty selection as an empty tags parameter", () => {
  const params = new URLSearchParams(trendsQuery({ asset: "x/y", keys: [], range: "1h" }));
  assert.equal(params.get("tags"), "");
  assert.deepEqual(parseSelection(params.get("tags") ?? undefined), []);
});

test("groupByAsset gives one group per asset path, in first-seen order", () => {
  assert.deepEqual(groupByAsset([`${A}|a`, `${C}|b`, `${A}|c`, "junk"]), [
    { asset: A, tags: ["a", "c"] },
    { asset: C, tags: ["b"] },
  ]);
});

test("defaultSelection takes the separator tensions, sorted by station, up to the limit", () => {
  const tags = [
    { asset_path: A, tag: "e_stacking_separator_tension" },
    { asset_path: A, tag: "e_other" },
    { asset_path: C, tag: "c_stacking_separator_tension" },
  ];
  assert.deepEqual(defaultSelection(tags, 10), [`${C}|c_stacking_separator_tension`, `${A}|e_stacking_separator_tension`]);
  assert.deepEqual(defaultSelection(tags, 1), [`${C}|c_stacking_separator_tension`]);
  assert.deepEqual(defaultSelection([], 10), []);
});

test("seriesLabel is the station code and the tag", () => {
  assert.equal(seriesLabel(`${A}|e_stacking_separator_tension`), "E · e_stacking_separator_tension");
  assert.equal(seriesLabel("junk"), "junk");
});

test("inRcaScope allows the pilot stacker and what is under it, and nothing else", () => {
  assert.equal(stackerPath(7), "de.sz/cp/stacking/7");
  assert.equal(inRcaScope("de.sz/cp/stacking/7", [7]), true);
  assert.equal(inRcaScope(A, [7]), true);
  assert.equal(inRcaScope("de.sz/cp/stacking/7/", [7]), true);
  assert.equal(inRcaScope("de.sz/cp/stacking/12", [7]), false);
  assert.equal(inRcaScope("de.sz/cp/stacking/70", [7]), false);
  assert.equal(inRcaScope("de.sz/cp/stacking/7/../8", [7]), false);
  assert.equal(inRcaScope("de.sz/cp/stacking", [7]), false);
  assert.equal(inRcaScope("other", [7]), false);
  assert.equal(inRcaScope(A, []), false);
});

test("livePoints keeps numbers and booleans of the selected keys, in 10 s buckets", () => {
  const selected = new Set([`${A}|a`, `${A}|b`, `${A}|s`]);
  const t0 = Date.parse("2026-11-19T12:00:03.500Z");
  const out = livePoints(
    [
      { asset_path: A, tag: "a", value: 4.5, timestamp: "2026-11-19T12:00:03.500Z" },
      { asset_path: A, tag: "a", value: 4.6, timestamp: "2026-11-19T12:00:07.000Z" },
      { asset_path: A, tag: "b", value: true, timestamp: "2026-11-19T12:00:03.500Z" },
      { asset_path: A, tag: "s", value: "text", timestamp: "2026-11-19T12:00:03.500Z" },
      { asset_path: A, tag: "x", value: 1, timestamp: "2026-11-19T12:00:03.500Z" },
      { asset_path: A, tag: "a", value: 1, timestamp: "not a date" },
    ],
    selected,
  );
  const bucket = Math.floor(t0 / LIVE_BUCKET_MS) * LIVE_BUCKET_MS;
  assert.deepEqual(out[`${A}|a`], [[bucket, 4.6]]);
  assert.deepEqual(out[`${A}|b`], [[bucket, 1]]);
  assert.equal(`${A}|s` in out, false);
  assert.equal(`${A}|x` in out, false);
});

test("applyLive appends in order, replaces equal times and drops what left the window", () => {
  const minute = 60_000;
  const store: Record<string, Points> = { k: [[0, 1], [minute, 2], [2 * minute, 3]] };
  const next = applyLive(store, { k: [[2 * minute, 30], [3 * minute, 4]] }, 2 * minute, MAX_POINTS_PER_SERIES);
  assert.deepEqual(next.k, [[minute, 2], [2 * minute, 30], [3 * minute, 4]]);
  assert.deepEqual(store.k, [[0, 1], [minute, 2], [2 * minute, 3]], "input is untouched");
});

test("applyLive sorts points that arrive late and moves the window with the latest point of any series", () => {
  const next = applyLive(
    { a: [[100, 1]], b: [[1000, 1]] },
    { a: [[300, 3], [200, 2]] },
    500,
    MAX_POINTS_PER_SERIES,
  );
  assert.deepEqual(next.a, [], "ends at 1000, so the window starts at 500");
  assert.deepEqual(next.b, [[1000, 1]]);
  const later = applyLive({ a: [] }, { a: [[900, 3], [800, 2], [850, 5]] }, 500, MAX_POINTS_PER_SERIES);
  assert.deepEqual(later.a, [[800, 2], [850, 5], [900, 3]]);
});

test("applyLive creates a series for a new key and caps the length, newest kept", () => {
  const incoming = Array.from({ length: 12 }, (_, i): [number, number] => [i, i]);
  const next = applyLive({}, { fresh: incoming }, 1000, 5);
  assert.deepEqual(next.fresh.map((p) => p[0]), [7, 8, 9, 10, 11]);
});

test("applyLive leaves keys outside the update alone and returns the same store for an empty update", () => {
  const store: Record<string, Points> = { k: [[5, 1]] };
  assert.equal(applyLive(store, {}, 1000, 10), store);
});

test("mergeRows joins series on time and leaves a gap where a series has no point", () => {
  const rows = mergeRows([
    { key: "s0", points: [[10, 1], [30, 3]] },
    { key: "s1", points: [[10, 5], [20, 6]] },
  ]);
  assert.deepEqual(rows, [
    { t: 10, s0: 1, s1: 5 },
    { t: 20, s1: 6 },
    { t: 30, s0: 3 },
  ]);
});

test("normalizeSeries keys by asset and tag, drops nulls and orders by time", () => {
  const out = normalizeSeries(A, [
    { tag: "a", points: [[20, 2], [10, null], [5, 1]] },
    { tag: "empty", points: [] },
  ]);
  assert.deepEqual(out, { [`${A}|a`]: [[5, 1], [20, 2]], [`${A}|empty`]: [] });
});

test("windowBounds ends at the source clock and reaches back by the range", () => {
  assert.deepEqual(windowBounds("2026-11-19T12:00:00Z", "15m"), {
    start: "2026-11-19T11:45:00.000Z",
    end: "2026-11-19T12:00:00.000Z",
  });
  assert.equal(windowBounds("2026-11-19T12:00:00Z", "6h")?.start, "2026-11-19T06:00:00.000Z");
  assert.equal(windowBounds("soon", "1h"), null);
});

// Copied from a real GET /v1/incidents/{id} answer (window_start / window_end), and the form the link carries back.
const API_START = "2026-11-19T11:50:19.153000Z";
const API_END = "2026-11-19T12:25:44.430000Z";

test("parseFixedWindow accepts exactly what the API emits for window_start and window_end, unchanged", () => {
  assert.deepEqual(parseFixedWindow(API_START, API_END), { start: API_START, end: API_END });
  assert.deepEqual(parseFixedWindow("2026-11-19T11:50:19.153000+00:00", "2026-11-19T12:25:44+00:00"), {
    start: "2026-11-19T11:50:19.153000+00:00",
    end: "2026-11-19T12:25:44+00:00",
  });
});

test("parseFixedWindow survives the incident page's link (URLSearchParams round trip, no range)", () => {
  const query = trendsQuery({ asset: "de.sz/cp/stacking/7", keys: [`${A}|e_tension`], from: API_START, to: API_END });
  const params = new URLSearchParams(query);
  assert.equal(params.has("range"), false);
  assert.deepEqual(parseFixedWindow(params.get("from") ?? undefined, params.get("to") ?? undefined), { start: API_START, end: API_END });
});

test("parseFixedWindow refuses reversed, equal, longer than 7 days, a time without a zone, garbage and missing values", () => {
  assert.equal(parseFixedWindow(API_END, API_START), null);
  assert.equal(parseFixedWindow(API_START, API_START), null);
  assert.equal(parseFixedWindow("2026-11-12T00:00:00Z", "2026-11-19T00:00:01Z"), null);
  assert.deepEqual(parseFixedWindow("2026-11-12T00:00:00Z", "2026-11-19T00:00:00Z"), {
    start: "2026-11-12T00:00:00Z",
    end: "2026-11-19T00:00:00Z",
  });
  assert.equal(parseFixedWindow("2026-11-19T11:50:19", "2026-11-19T12:25:44"), null);
  assert.equal(parseFixedWindow("2026-11-19T11:50:19 00:00", API_END), null);
  assert.equal(parseFixedWindow("yesterday", "today"), null);
  assert.equal(parseFixedWindow("2026-13-45T99:00:00Z", API_END), null);
  assert.equal(parseFixedWindow(API_START, undefined), null);
  assert.equal(parseFixedWindow(undefined, API_END), null);
  assert.equal(parseFixedWindow(undefined, undefined), null);
  assert.equal(parseFixedWindow("", ""), null);
});

function anomaly(over: Partial<Anomaly>): Anomaly {
  return {
    id: "00fca849-afac-563e-b50e-19468312b87e",
    stacker: 7,
    asset_path: A,
    tag: "e_tension",
    detector: "ewma",
    started_at: "2026-11-19T12:00:00.000000Z",
    ended_at: "2026-11-19T12:01:00.000000Z",
    peak: 3,
    score: 5,
    direction: "low",
    source: "replay",
    ...over,
  };
}

const T = (iso: string) => Date.parse(iso);

test("anomalyBandsFor keeps only the selected asset|tag keys and sets the key", () => {
  const bands = anomalyBandsFor(
    [anomaly({}), anomaly({ tag: "other" }), anomaly({ asset_path: C })],
    [`${A}|e_tension`],
    T("2026-11-19T11:00:00Z"),
    T("2026-11-19T13:00:00Z"),
  );
  assert.deepEqual(bands, [{ start: T("2026-11-19T12:00:00Z"), end: T("2026-11-19T12:01:00Z"), key: `${A}|e_tension` }]);
});

test("anomalyBandsFor ends an open anomaly at the window end and clamps to the window", () => {
  const startMs = T("2026-11-19T12:00:00Z");
  const endMs = T("2026-11-19T12:30:00Z");
  const key = `${A}|e_tension`;
  const bands = anomalyBandsFor(
    [
      anomaly({ started_at: "2026-11-19T12:20:00Z", ended_at: null }),
      anomaly({ started_at: "2026-11-19T11:50:00Z", ended_at: "2026-11-19T12:05:00Z" }),
      anomaly({ started_at: "2026-11-19T12:25:00Z", ended_at: "2026-11-19T12:45:00Z" }),
    ],
    [key],
    startMs,
    endMs,
  );
  assert.deepEqual(bands, [
    { start: T("2026-11-19T12:20:00Z"), end: endMs, key },
    { start: startMs, end: T("2026-11-19T12:05:00Z"), key },
    { start: T("2026-11-19T12:25:00Z"), end: endMs, key },
  ]);
});

test("anomalyBandsFor drops anomalies outside the window and ones with an unreadable time", () => {
  const bands = anomalyBandsFor(
    [
      anomaly({ started_at: "2026-11-19T10:00:00Z", ended_at: "2026-11-19T10:05:00Z" }),
      anomaly({ started_at: "2026-11-19T14:00:00Z", ended_at: null }),
      anomaly({ started_at: "garbage" }),
    ],
    [`${A}|e_tension`],
    T("2026-11-19T12:00:00Z"),
    T("2026-11-19T13:00:00Z"),
  );
  assert.deepEqual(bands, []);
  assert.deepEqual(anomalyBandsFor([anomaly({})], [], 0, Infinity), []);
});

test("anomalyParams: a fixed window sends start and end, live sends hours that cover the range", () => {
  const fixed = { start: API_START, end: API_END };
  assert.deepEqual(anomalyParams({ stacker: 7, range: "1h", fixed }), { stacker: 7, start: API_START, end: API_END, limit: ANOMALY_LIMIT });
  assert.deepEqual(anomalyParams({ stacker: 7, range: "15m" }), { stacker: 7, hours: 1, limit: ANOMALY_LIMIT });
  assert.deepEqual(anomalyParams({ stacker: 7, range: "1h" }), { stacker: 7, hours: 1, limit: ANOMALY_LIMIT });
  assert.deepEqual(anomalyParams({ stacker: 7, range: "6h" }), { stacker: 7, hours: 6, limit: ANOMALY_LIMIT });
  assert.deepEqual(anomalyParams({ stacker: null, range: "6h" }), { hours: 6, limit: ANOMALY_LIMIT });
  assert.equal(ANOMALY_LIMIT, 1000);
});

test("anomalyQuery is the same parameters as a query string, times unchanged", () => {
  const params = new URLSearchParams(anomalyQuery(anomalyParams({ stacker: 7, range: "1h", fixed: { start: API_START, end: API_END } })));
  assert.equal(params.get("stacker"), "7");
  assert.equal(params.get("start"), API_START);
  assert.equal(params.get("end"), API_END);
  assert.equal(params.get("limit"), "1000");
  assert.equal(params.has("hours"), false);
  assert.equal(new URLSearchParams(anomalyQuery(anomalyParams({ stacker: 7, range: "6h" }))).get("hours"), "6");
});

test("stackerOf reads the stacker number from its path or anything under it", () => {
  assert.equal(stackerOf("de.sz/cp/stacking/7"), 7);
  assert.equal(stackerOf(A), 7);
  assert.equal(stackerOf("/de.sz/cp/stacking/12/"), 12);
  assert.equal(stackerOf("de.sz/cp/stacking/7/../8"), null);
  assert.equal(stackerOf("other"), null);
});

test("upsertAnomaly replaces a known id (an open anomaly that has ended) and adds a new one, without touching its input", () => {
  const open = anomaly({ ended_at: null });
  const other = anomaly({ id: "76682d73-3eeb-5d0c-bc10-dad33e7216e5", tag: "other" });
  const list = [open, other];

  const ended = anomaly({ ended_at: "2026-11-19T12:02:00.000000Z" });
  const replaced = upsertAnomaly(list, ended);
  assert.deepEqual(replaced, [ended, other]);
  assert.equal(list[0].ended_at, null, "input is untouched");

  const fresh = anomaly({ id: "1dc06c92-95c0-5d16-b78d-621571714faa", tag: "new" });
  assert.deepEqual(upsertAnomaly(list, fresh), [open, other, fresh]);
  assert.equal(list.length, 2);
  assert.deepEqual(upsertAnomaly([], fresh), [fresh]);
});

test("pruneAnomalies drops the ones that ended before the window and keeps open, unreadable and overlapping ones", () => {
  const old = anomaly({ id: "a1", started_at: "2026-11-19T09:00:00Z", ended_at: "2026-11-19T09:05:00Z" });
  const overlapping = anomaly({ id: "a2", started_at: "2026-11-19T11:55:00Z", ended_at: "2026-11-19T12:05:00Z" });
  const open = anomaly({ id: "a3", started_at: "2026-11-19T08:00:00Z", ended_at: null });
  const unreadable = anomaly({ id: "a4", started_at: "2026-11-19T09:00:00Z", ended_at: "garbage" });
  const list = [old, overlapping, open, unreadable];
  const start = T("2026-11-19T12:00:00Z");
  assert.deepEqual(pruneAnomalies(list, start), [overlapping, open, unreadable]);
  assert.equal(list.length, 4, "input is untouched");
  const kept = [overlapping, open];
  assert.equal(pruneAnomalies(kept, start), kept, "nothing to drop: the same list, so React doesn't re-render");
});

test("bandsSummary lists each band with its series and UTC times, and counts what it leaves out", () => {
  const key = `${C}|c_stacking_separator_tension`;
  const band = (from: string, to: string) => ({ start: T(from), end: T(to), key });
  assert.equal(bandsSummary([]), "");
  assert.equal(
    bandsSummary([band("2026-11-19T12:03:12Z", "2026-11-19T12:03:23Z")]),
    "Anomaly on C · c_stacking_separator_tension 12:03:12–12:03:23 UTC.",
  );
  const many = Array.from({ length: 12 }, (_, i) => band(`2026-11-19T12:${String(i).padStart(2, "0")}:00Z`, `2026-11-19T12:${String(i).padStart(2, "0")}:30Z`));
  const text = bandsSummary(many, 10);
  assert.equal(text.match(/Anomaly on/g)?.length, 10);
  assert.ok(text.endsWith("2 more not listed."), text);
});

test("liveWindowEnd is the later of the last fetch's end and the newest point, never the wall clock", () => {
  assert.equal(liveWindowEnd({}, 1000), 1000);
  assert.equal(liveWindowEnd({ a: [[900, 1]], b: [] }, 1000), 1000);
  assert.equal(liveWindowEnd({ a: [[900, 1]], b: [[1500, 2]] }, 1000), 1500);
});
