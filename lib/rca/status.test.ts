import assert from "node:assert/strict";
import { test } from "node:test";
import type { components } from "@/lib/api/types";
import { STATUS_META, STATUS_ORDER, formatFreshness, formatUtcTime, statusCounts } from "./status.ts";

type StackerState = components["schemas"]["StackerState"];

function state(stacker: number, status: StackerState["status"]): StackerState {
  return {
    stacker,
    status,
    active_alarms: 0,
    last_seen: null,
    packml_mode: null,
    packml_state: null,
    since: null,
    top_alarm: null,
  };
}

test("statusCounts counts 32 stackers and zero-fills the rest", () => {
  const states = Array.from({ length: 32 }, (_, i) => {
    const status = i < 20 ? "running" : i < 27 ? "stopped" : "unconfirmed";
    return state(i + 1, status);
  });
  assert.deepEqual(statusCounts(states), { running: 20, stopped: 7, suspended: 0, unconfirmed: 5 });
});

test("statusCounts of nothing has all four keys at zero", () => {
  assert.deepEqual(statusCounts([]), { running: 0, stopped: 0, suspended: 0, unconfirmed: 0 });
});

const NOW = new Date("2026-11-19T10:00:00.000Z");

test("formatFreshness reads null as No data", () => {
  assert.equal(formatFreshness(null, NOW), "No data");
});

test("formatFreshness uses seconds under a minute", () => {
  assert.equal(formatFreshness("2026-11-19T09:59:55.900Z", NOW), "4 s");
  assert.equal(formatFreshness("2026-11-19T09:59:55.000Z", NOW), "5 s");
  assert.equal(formatFreshness("2026-11-19T10:00:00.000Z", NOW), "0 s");
  assert.equal(formatFreshness("2026-11-19T09:59:01.000Z", NOW), "59 s");
});

test("formatFreshness uses minutes under an hour, rounded down", () => {
  assert.equal(formatFreshness("2026-11-19T09:59:00.000Z", NOW), "1 min");
  assert.equal(formatFreshness("2026-11-19T09:55:30.000Z", NOW), "4 min");
  assert.equal(formatFreshness("2026-11-19T09:00:01.000Z", NOW), "59 min");
});

test("formatFreshness uses hours from an hour up, rounded down", () => {
  assert.equal(formatFreshness("2026-11-19T09:00:00.000Z", NOW), "1 h");
  assert.equal(formatFreshness("2026-11-19T07:15:00.000Z", NOW), "2 h");
  assert.equal(formatFreshness("2026-11-17T10:00:00.000Z", NOW), "48 h");
});

test("formatFreshness treats a future timestamp as 0 s", () => {
  assert.equal(formatFreshness("2026-11-19T10:00:30.000Z", NOW), "0 s");
});

test("formatFreshness treats an unreadable timestamp as No data", () => {
  assert.equal(formatFreshness("not a date", NOW), "No data");
});

test("every status has a label, an icon key and literal classes", () => {
  assert.deepEqual([...STATUS_ORDER].sort(), ["running", "stopped", "suspended", "unconfirmed"]);
  const labels = new Set<string>();
  for (const status of STATUS_ORDER) {
    const meta = STATUS_META[status];
    assert.ok(meta.label.length > 0, `${status} label`);
    assert.ok(meta.icon.length > 0, `${status} icon`);
    assert.match(meta.tileClass, /bg-status-/, `${status} tile class`);
    assert.match(meta.tileClass, /text-status-.*-foreground/, `${status} tile text class`);
    assert.match(meta.dotClass, /bg-status-/, `${status} dot class`);
    labels.add(meta.label);
  }
  assert.equal(labels.size, 4);
  assert.deepEqual(
    STATUS_ORDER.map((s) => STATUS_META[s].label),
    ["Running", "Stopped", "Suspended", "No data"],
  );
  assert.deepEqual(
    STATUS_ORDER.map((s) => STATUS_META[s].icon),
    ["play", "square", "pause", "circle-dashed"],
  );
});

test("unconfirmed tiles are hatched, the others are not", () => {
  assert.match(STATUS_META.unconfirmed.tileClass, /status-hatched/);
  for (const status of ["running", "stopped", "suspended"] as const) {
    assert.doesNotMatch(STATUS_META[status].tileClass, /status-hatched/);
  }
});

test("formatUtcTime reads the time in UTC", () => {
  assert.equal(formatUtcTime("2026-11-19T14:03:09Z"), "19 Nov 14:03 UTC");
  assert.equal(formatUtcTime("2026-11-19T23:59:00+02:00"), "19 Nov 21:59 UTC");
  assert.equal(formatUtcTime(null), "No data");
  assert.equal(formatUtcTime(null, { seconds: true }), "No data");
  assert.equal(formatUtcTime("later"), "No data");
});

test("every status has a fill class built from its own token, for SVG shapes", () => {
  for (const status of STATUS_ORDER) {
    assert.equal(STATUS_META[status].fillClass, `fill-status-${status === "unconfirmed" ? "unknown" : status}`);
  }
});

test("formatUtcTime with seconds keeps the date and zero-pads the seconds", () => {
  assert.equal(formatUtcTime("2026-11-19T10:37:39Z", { seconds: true }), "19 Nov 10:37:39 UTC");
  assert.equal(formatUtcTime("2026-11-19T10:37:09.987654+00:00", { seconds: true }), "19 Nov 10:37:09 UTC");
  assert.equal(formatUtcTime("2026-11-19T23:59:05+02:00", { seconds: true }), "19 Nov 21:59:05 UTC");
  assert.equal(formatUtcTime("2026-11-19T10:37:39Z", { seconds: false }), "19 Nov 10:37 UTC");
  assert.equal(formatUtcTime("later", { seconds: true }), "No data");
});
