import assert from "node:assert/strict";
import { test } from "node:test";
import { INCIDENT_HISTORY_HOURS, INCIDENT_RANGE_HOURS, JOURNAL_HOURS, rangeLabel } from "./ranges.ts";

test("the history the pages can look back over is the 30 days the twin keeps", () => {
  assert.equal(INCIDENT_HISTORY_HOURS, 30 * 24);
  assert.deepEqual([...INCIDENT_RANGE_HOURS], [24, 168, INCIDENT_HISTORY_HOURS]);
  assert.deepEqual([...JOURNAL_HOURS], [24, 168]);
});

test("rangeLabel: hours below two days, whole days from there", () => {
  assert.equal(rangeLabel(6), "6 h");
  assert.equal(rangeLabel(24), "24 h");
  assert.equal(rangeLabel(48), "2 d");
  assert.equal(rangeLabel(168), "7 d");
  assert.equal(rangeLabel(INCIDENT_HISTORY_HOURS), "30 d");
});
