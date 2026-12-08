import assert from "node:assert/strict";
import { test } from "node:test";
import type { TimelineItem } from "./incidents.ts";
import { STATION_ORDER, clockTime, describeItem, layoutTimeline, packmlStatus, tickStepMinutes } from "./timeline.ts";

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
  assert.deepEqual(m.spans.map((s) => [s.kind, s.x0, s.x1, s.open]), [["stop", 0.5, 1, true]]);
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

test("tick step: 2 min up to 30 min, 5 min up to an hour, 10 min beyond", () => {
  const min = 60_000;
  assert.equal(tickStepMinutes(14 * min), 2);
  assert.equal(tickStepMinutes(30 * min), 2);
  assert.equal(tickStepMinutes(31 * min), 5);
  assert.equal(tickStepMinutes(60 * min), 5);
  assert.equal(tickStepMinutes(61 * min), 10);
  const hour = layoutTimeline([], "2026-11-19T12:00:00Z", "2026-11-19T13:00:00Z").ticks;
  assert.deepEqual(hour.map((tick) => tick.label).slice(0, 4), ["12:00", "12:05", "12:10", "12:15"]);
  assert.equal(hour.length, 13);
  const long = layoutTimeline([], "2026-11-19T12:00:00Z", "2026-11-19T14:00:00Z").ticks;
  assert.deepEqual(long.map((tick) => tick.label).slice(0, 3), ["12:00", "12:10", "12:20"]);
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