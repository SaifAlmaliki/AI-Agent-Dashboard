import assert from "node:assert/strict";
import { test } from "node:test";
import { plantCopy, replayLabel } from "./copy.ts";

test("replayLabel reads the day in UTC", () => {
  assert.equal(replayLabel("2026-11-19T10:00:00Z"), "Replay · 19 Nov 2026");
  assert.equal(replayLabel("2026-11-19T23:59:59Z"), "Replay · 19 Nov 2026");
  assert.equal(replayLabel("2026-09-01T00:00:00Z"), "Replay · 1 Sep 2026");
});

test("replayLabel falls back when the date is unreadable", () => {
  assert.equal(replayLabel("later"), "Replay");
});

test("plant copy has the agreed strings", () => {
  assert.equal(plantCopy.overview.title, "Stacking area");
  assert.equal(plantCopy.badges.readOnly, "Read-only — no PLC writes");
  assert.equal(plantCopy.unavailable.message, "The twin service isn't reachable. Check that rca-api is running.");
  assert.equal(plantCopy.trends.tagLimitMessage, "You can compare up to 10 tags.");
  assert.equal(plantCopy.status.unconfirmed, "No data");
});
