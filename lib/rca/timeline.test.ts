import assert from "node:assert/strict";
import { test } from "node:test";
import type { TimelineItem } from "./incidents.ts";
import { STATION_ORDER, clockTime, describeFlapping, describeItem, layoutTimeline, packmlStatus, tickStepMinutes } from "./timeline.ts";

const START = "2026-11-19T12:00:00Z";
const END = "2026-11-19T12:14:00Z";

function item(partial: Partial<TimelineItem> & Pick<TimelineItem, "kind" | "at">): TimelineItem {
  return { station: "M", label: partial.kind, ignored: false, ...partial };
}

function row(layout: ReturnType<typeof layoutTimeline>, station: string) {
  const found = layout.rows.find((candidate) => candidate.station === station);
  assert.ok(found, `row ${station}`);
  return found;
}

test("STATION_ORDER is the plant's station order", () => {
  assert.deepEqual([...STATION_ORDER], ["M", "A", "K", "C", "D", "E", "G"]);
});

test("a mark at the window start has x 0, at the end x 1, and outside the window it is clamped", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "alarm", at: START, station: "E" }),
      item({ kind: "alarm", at: END, station: "E" }),
      item({ kind: "alarm", at: "2026-11-19T11:00:00Z", station: "E" }),
      item({ kind: "alarm", at: "2026-11-19T13:00:00Z", station: "E" }),
      item({ kind: "alarm", at: "2026-11-19T12:07:00Z", station: "E" }),
    ],
    START,
    END,
  );
  assert.deepEqual(row(layout, "E").marks.map((mark) => mark.x), [0, 0, 0.5, 1, 1]);
});

test("rows follow STATION_ORDER, unknown stations come last, and a station without items has no row (M always has one)", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "alarm", at: START, station: "G" }),
      item({ kind: "alarm", at: START, station: "Z" }),
      item({ kind: "alarm", at: START, station: "A" }),
      item({ kind: "alarm", at: START, station: "E" }),
      item({ kind: "alarm", at: START, station: "B" }),
    ],
    START,
    END,
  );
  assert.deepEqual(
    layout.rows.map((r) => r.station),
    ["M", "A", "E", "G", "B", "Z"],
  );
  assert.deepEqual(layoutTimeline([], START, END).rows.map((r) => r.station), ["M"]);
});

test("PackML items become bands on row M only, coloured by status; an open end runs to the window end", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "packml", at: START, until: "2026-11-19T12:07:00Z", code: 6 }),
      item({ kind: "packml", at: "2026-11-19T12:07:00Z", until: "2026-11-19T12:10:30Z", code: 2 }),
      item({ kind: "packml", at: "2026-11-19T12:10:30Z", until: null, code: 4, station: "E" }),
    ],
    START,
    END,
  );
  assert.deepEqual(
    row(layout, "M").packml.map((band) => [band.x0, band.x1, band.status, band.code]),
    [
      [0, 0.5, "running", 6],
      [0.5, 0.75, "stopped", 2],
      [0.75, 1, "suspended", 4],
    ],
  );
  assert.equal(layout.rows.some((r) => r.station === "E"), false);
  assert.ok(layout.rows.filter((r) => r.station !== "M").every((r) => r.packml.length === 0));
});

test("packmlStatus: 6 is running, the stopped set is stopped, everything else is suspended, no code is unconfirmed", () => {
  assert.equal(packmlStatus(6), "running");
  for (const code of [2, 7, 8, 9, 10, 11]) assert.equal(packmlStatus(code), "stopped", String(code));
  for (const code of [1, 3, 4, 5, 12, 13, 14, 15]) assert.equal(packmlStatus(code), "suspended", String(code));
  assert.equal(packmlStatus(null), "unconfirmed");
  assert.equal(packmlStatus(undefined), "unconfirmed");
});

test("alarms and modes are marks, anomalies and stops are spans; an item without `until` is open (undefined == null)", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "alarm", at: "2026-11-19T12:03:30Z", station: "E", alert_type: "alarm", alarm_state: "active", ignored: true }),
      item({ kind: "mode", at: "2026-11-19T12:07:00Z", station: "M" }),
      item({ kind: "anomaly", at: "2026-11-19T12:01:45Z", until: "2026-11-19T12:03:30Z", station: "E", tag: "t" }),
      item({ kind: "stop", at: "2026-11-19T12:07:00Z" }),
    ],
    START,
    END,
  );
  const e = row(layout, "E");
  assert.deepEqual(e.marks.map((m) => [m.kind, m.x, m.ignored]), [["alarm", 0.25, true]]);
  assert.deepEqual(e.spans.map((s) => [s.kind, s.x0, s.x1, s.open]), [["anomaly", 0.125, 0.25, false]]);
  const m = row(layout, "M");
  assert.deepEqual(m.marks.map((mark) => [mark.kind, mark.x]), [["mode", 0.5]]);
  assert.deepEqual(m.spans.map((s) => [s.kind, s.x0, s.x1, s.open]), [["stop", 0.5, 12 / 14, true]]);
});

test("marks are ordered by time and keep their item; unreadable times are dropped", () => {
  const later = item({ kind: "alarm", at: "2026-11-19T12:10:00Z", station: "A", label: "later" });
  const earlier = item({ kind: "alarm", at: "2026-11-19T12:02:00Z", station: "A", label: "earlier" });
  const broken = item({ kind: "alarm", at: "not a time", station: "A", label: "broken" });
  const layout = layoutTimeline([later, broken, earlier], START, END);
  assert.deepEqual(row(layout, "A").marks.map((mark) => mark.item.label), ["earlier", "later"]);
});

test("ticks every 2 min in a 14-min window, labelled HH:MM in UTC, x as fractions", () => {
  const { ticks } = layoutTimeline([], START, END);
  assert.deepEqual(
    ticks.map((tick) => tick.label),
    ["12:00", "12:02", "12:04", "12:06", "12:08", "12:10", "12:12", "12:14"],
  );
  assert.equal(ticks[0].x, 0);
  assert.equal(ticks[ticks.length - 1].x, 1);
  assert.ok(Math.abs(ticks[1].x - 2 / 14) < 1e-9);
});

test("ticks start on the first clock-aligned minute inside the window", () => {
  const { ticks } = layoutTimeline([], "2026-11-19T12:01:10Z", "2026-11-19T12:11:10Z");
  assert.deepEqual(ticks.map((tick) => tick.label), ["12:02", "12:04", "12:06", "12:08", "12:10"]);
  assert.ok(ticks.every((tick) => tick.x >= 0 && tick.x <= 1));
});

test("tick step: 2 min up to 30 min, 5 min up to an hour, then the smallest of 10/30/60/120 with at most 12 ticks", () => {
  const min = 60_000;
  assert.equal(tickStepMinutes(14 * min), 2);
  assert.equal(tickStepMinutes(30 * min), 2);
  assert.equal(tickStepMinutes(31 * min), 5);
  assert.equal(tickStepMinutes(60 * min), 5);
  assert.equal(tickStepMinutes(61 * min), 10);
  assert.equal(tickStepMinutes(110 * min), 10);
  assert.equal(tickStepMinutes(120 * min), 30);
  assert.equal(tickStepMinutes(5.5 * 60 * min), 30);
  assert.equal(tickStepMinutes(8 * 60 * min), 60);
  assert.equal(tickStepMinutes(11 * 60 * min), 60);
  assert.equal(tickStepMinutes(12 * 60 * min), 120);
  assert.equal(tickStepMinutes(72 * 60 * min), 120, "the largest step is the cap");
  const hour = layoutTimeline([], "2026-11-19T12:00:00Z", "2026-11-19T13:00:00Z").ticks;
  assert.deepEqual(hour.map((tick) => tick.label).slice(0, 4), ["12:00", "12:05", "12:10", "12:15"]);
  assert.equal(hour.length, 13);
  const long = layoutTimeline([], "2026-11-19T12:00:00Z", "2026-11-19T14:00:00Z").ticks;
  assert.deepEqual(long.map((tick) => tick.label).slice(0, 3), ["12:00", "12:30", "13:00"]);
});

test("an 8-hour window has at most 12 ticks, hourly, keyed by epoch time", () => {
  const { ticks } = layoutTimeline([], "2026-11-19T04:10:00Z", "2026-11-19T12:10:00Z");
  assert.deepEqual(ticks.map((tick) => tick.label), ["05:00", "06:00", "07:00", "08:00", "09:00", "10:00", "11:00", "12:00"]);
  assert.ok(ticks.length <= 12);
  assert.equal(ticks[0].at, Date.parse("2026-11-19T05:00:00Z"));
});

test("ticks past 24 h repeat labels but never keys", () => {
  const { ticks } = layoutTimeline([], "2026-11-19T00:00:00Z", "2026-11-21T06:00:00Z");
  assert.ok(new Set(ticks.map((tick) => tick.label)).size < ticks.length);
  assert.equal(new Set(ticks.map((tick) => tick.at)).size, ticks.length);
});

test("PackML bands use the API's status (manual Execute is suspended); null is unconfirmed; a missing status falls back to the state group", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "packml", at: START, until: "2026-11-19T12:04:00Z", code: 6, status: "suspended" }),
      item({ kind: "packml", at: "2026-11-19T12:04:00Z", until: "2026-11-19T12:08:00Z", code: 99, status: null }),
      item({ kind: "packml", at: "2026-11-19T12:08:00Z", until: END, code: 2 }),
    ],
    START,
    END,
  );
  assert.deepEqual(row(layout, "M").packml.map((band) => band.status), ["suspended", "unconfirmed", "stopped"]);
});

test("neighbouring bands with the same status merge and keep how many changes they stand for", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "packml", at: START, until: "2026-11-19T12:03:00Z", code: 2, status: "stopped" }),
      item({ kind: "packml", at: "2026-11-19T12:03:00Z", until: "2026-11-19T12:05:00Z", code: 7, status: "stopped" }),
      item({ kind: "packml", at: "2026-11-19T12:05:00Z", until: "2026-11-19T12:07:00Z", code: 6, status: "running" }),
      item({ kind: "packml", at: "2026-11-19T12:07:00Z", until: END, code: 6, status: "suspended" }),
    ],
    START,
    END,
  );
  assert.deepEqual(
    row(layout, "M").packml.map((band) => [band.x0, band.x1, band.status, band.code, band.count]),
    [
      [0, 5 / 14, "stopped", null, 2],
      [5 / 14, 0.5, "running", 6, 1],
      [0.5, 1, "suspended", 6, 1],
    ],
  );
});

/** `n` PackML changes of `stepMs` each, alternating stopped / suspended, from `from`. */
function flaps(from: string, n: number, stepMs: number): TimelineItem[] {
  const start = Date.parse(from);
  return Array.from({ length: n }, (_, i) =>
    item({
      kind: "packml",
      at: new Date(start + i * stepMs).toISOString(),
      until: new Date(start + (i + 1) * stepMs).toISOString(),
      code: i % 2 === 0 ? 7 : 15,
      status: i % 2 === 0 ? "stopped" : "suspended",
      label: `PackML state ${i % 2 === 0 ? 7 : 15}`,
    }),
  );
}

const LONG_START = "2026-11-19T10:00:00Z";
const LONG_END = "2026-11-19T12:00:00Z";

test("a run of changes too short to see becomes one flapping band, wide bands stay", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "packml", at: LONG_START, until: "2026-11-19T10:30:00Z", code: 6, status: "running" }),
      ...flaps("2026-11-19T10:30:00Z", 1800, 500),
      item({ kind: "packml", at: "2026-11-19T10:45:00Z", until: LONG_END, code: 6, status: "running" }),
    ],
    LONG_START,
    LONG_END,
  );
  const bands = row(layout, "M").packml;
  assert.deepEqual(bands.map((band) => band.status), ["running", "flapping", "running"]);
  const flapping = bands[1];
  assert.equal(flapping.count, 1800);
  assert.deepEqual(flapping.statuses, ["stopped", "suspended"]);
  assert.equal(flapping.x0, 0.25);
  assert.equal(flapping.x1, 0.375);
  assert.equal(describeFlapping(flapping), "10:30–10:45 · PackML flapping: 1 800 changes (stopped/suspended)");
});

test("one narrow band between wide ones is not flapping", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "packml", at: LONG_START, until: "2026-11-19T11:00:00Z", code: 6, status: "running" }),
      item({ kind: "packml", at: "2026-11-19T11:00:00Z", until: "2026-11-19T11:00:05Z", code: 2, status: "stopped" }),
      item({ kind: "packml", at: "2026-11-19T11:00:05Z", until: LONG_END, code: 6, status: "running" }),
    ],
    LONG_START,
    LONG_END,
  );
  assert.deepEqual(row(layout, "M").packml.map((band) => band.status), ["running", "stopped", "running"]);
});

test("the list has one entry per flapping run; alarms, stops and the other PackML changes stay itemised, in time order", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "packml", at: LONG_START, until: "2026-11-19T10:30:00Z", code: 6, status: "running", label: "PackML state 6" }),
      ...flaps("2026-11-19T10:30:00Z", 100, 500),
      item({ kind: "packml", at: "2026-11-19T10:30:50Z", until: LONG_END, code: 6, status: "running", label: "PackML state 6" }),
      item({ kind: "alarm", at: "2026-11-19T10:30:20Z", station: "E", label: "mid-run alarm", alert_type: "alarm", alarm_state: "active" }),
      item({ kind: "stop", at: "2026-11-19T10:30:10Z", label: "Stop: x" }),
    ],
    LONG_START,
    LONG_END,
  );
  assert.equal(layout.list.length, 5);
  assert.match(layout.list[0].text, /^10:00:00–10:30:00 · Station M · PackML: PackML state 6 \(Running\)$/);
  assert.equal(layout.list[1].text, "10:30:00–10:30:50 · PackML flapping: 100 changes (stopped/suspended)");
  assert.match(layout.list[2].text, /Stop: x/);
  assert.match(layout.list[3].text, /mid-run alarm/);
  assert.match(layout.list[4].text, /^10:30:50–/);
  assert.equal(new Set(layout.list.map((entry) => entry.key)).size, layout.list.length);
});

test("an open stop or anomaly ends at the source now (the window end less 2 min); a closed one at its end", () => {
  const layout = layoutTimeline(
    [
      item({ kind: "stop", at: "2026-11-19T12:07:00Z", label: "Stop" }),
      item({ kind: "anomaly", at: "2026-11-19T12:01:00Z", until: "2026-11-19T12:02:00Z", station: "E" }),
      item({ kind: "anomaly", at: "2026-11-19T12:11:00Z", station: "E" }),
    ],
    START,
    END,
  );
  assert.deepEqual(row(layout, "M").spans.map((span) => [span.x0, span.x1, span.open]), [[0.5, 12 / 14, true]]);
  assert.deepEqual(
    row(layout, "E").spans.map((span) => [span.x0, span.x1, span.open]),
    [[1 / 14, 2 / 14, false], [11 / 14, 12 / 14, true]],
  );
});

test("an open span that starts after the source now has no negative width", () => {
  const layout = layoutTimeline([item({ kind: "stop", at: "2026-11-19T12:13:00Z" })], START, END);
  const [span] = row(layout, "M").spans;
  assert.ok(span.x1 >= span.x0);
});
test("an unreadable or empty window gives no ticks and clamps every x to 0", () => {
  assert.deepEqual(layoutTimeline([], "x", END).ticks, []);
  assert.deepEqual(layoutTimeline([], END, START).ticks, []);
  const layout = layoutTimeline([item({ kind: "alarm", at: START, station: "E" })], END, START);
  assert.deepEqual(row(layout, "E").marks.map((mark) => mark.x), [0]);
});

test("clockTime is HH:MM:SS in UTC", () => {
  assert.equal(clockTime("2026-11-19T12:03:30Z"), "12:03:30");
  assert.equal(clockTime("2026-11-19T14:03:30+02:00"), "12:03:30");
  assert.equal(clockTime("nope"), "—");
});

test("describeItem says when, where, what; spans show their end or 'ongoing'; resets and ignored alarms are marked", () => {
  assert.equal(
    describeItem(item({ kind: "alarm", at: "2026-11-19T12:03:30Z", station: "E", label: "Separator unwinding correction", alert_type: "alarm", alarm_state: "active" })),
    "12:03:30 · Station E · Alarm: Separator unwinding correction",
  );
  assert.equal(
    describeItem(item({ kind: "alarm", at: "2026-11-19T12:04:00Z", station: "E", label: "Duplex off", alert_type: "info", alarm_state: "reset", ignored: true })),
    "12:04:00 · Station E · Info: Duplex off (reset, ignored)",
  );
  assert.equal(
    describeItem(item({ kind: "packml", at: START, until: "2026-11-19T12:07:00Z", label: "PackML state 6", code: 6 })),
    "12:00:00–12:07:00 · Station M · PackML: PackML state 6 (Running)",
  );
  assert.equal(
    describeItem(item({ kind: "stop", at: "2026-11-19T12:07:00Z", label: "Stop: x" })),
    "12:07:00–ongoing · Station M · Stop: x",
  );
});
