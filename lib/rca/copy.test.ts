import assert from "node:assert/strict";
import { test } from "node:test";
import { dismissedBy, incidentLinkPrefix, plantCopy, reasonCounter, replayLabel, stackerLabel, stackerNumber, stopSummary } from "./copy.ts";
import { INCIDENT_RANGE_HOURS } from "./incidents.ts";
import { INCIDENT_HISTORY_HOURS } from "./ranges.ts";
import { JOURNAL_HOURS } from "./journal.ts";

test("stackerLabel zero-pads the number", () => {
  assert.equal(stackerNumber(7), "07");
  assert.equal(stackerLabel(7), "Stacker 07");
  assert.equal(stackerLabel(32), "Stacker 32");
});

test("stopSummary names the stacker, duration and, for manual stops, the mode", () => {
  assert.equal(stopSummary(7, "4 min", false), "Stacker 07 stopped · 4 min");
  assert.equal(stopSummary(7, "45 s", true), "Stacker 07 stopped · 45 s · Manual");
});

test("incident and detection copy", () => {
  assert.equal(plantCopy.banner.title, "PRIORITY STOP");
  assert.equal(plantCopy.banner.investigate, "Investigate →");
  assert.equal(plantCopy.incidents.loadError, "Couldn't load incidents.");
  assert.equal(plantCopy.incidents.recentEmpty, "No incidents in the last 30 days.");
  assert.equal(
    plantCopy.detection.paused,
    "Detection paused — stops and incidents aren't being recorded. Check that rca-detect is running.",
  );
});

test("incident list copy: range labels follow the allowed ranges, link prefix names the stacker", () => {
  assert.deepEqual(
    plantCopy.incidents.ranges.map((range) => [range.hours, range.label]),
    [[24, "24 h"], [168, "7 d"], [720, "30 d"]],
  );
  assert.deepEqual(plantCopy.incidents.ranges.map((range) => range.hours), [...INCIDENT_RANGE_HOURS]);
  assert.equal(incidentLinkPrefix(7), "Stacker 07 incident, ");
  assert.equal(plantCopy.incidents.empty, "No incidents in this period.");
});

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

test("incident detail copy: toggles, dismissal messages and the dismissed line", () => {
  const { detail, dismiss } = plantCopy.incidents;
  assert.equal(detail.timelineTitle, "Timeline");
  assert.equal(detail.stopsTitle, "Stops");
  assert.equal(detail.showIgnored, "Show ignored alarms");
  assert.equal(detail.showInfo, "Show info messages");
  assert.equal(dismiss.button, "Dismiss");
  assert.equal(dismiss.conflict, "Someone already dismissed this incident.");
  assert.equal(dismissedBy("Ada", "19 Nov 12:30 UTC", "sensor test"), "Dismissed by Ada at 19 Nov 12:30 UTC: sensor test");
  assert.equal(dismissedBy(null, "19 Nov 12:30 UTC", undefined), "Dismissed by someone at 19 Nov 12:30 UTC:");
  assert.equal(reasonCounter(12, 500), "12 / 500");
});

test("journal copy: ignored badge title carries the reason, ranges follow the allowed hours", () => {
  assert.equal(plantCopy.journal.title, "Alarm journal");
  assert.equal(plantCopy.journal.ignoredTitle("duplex detection not enabled"), "Ignored: duplex detection not enabled");
  assert.equal(plantCopy.journal.ignoredTitle(null), "Ignored");
  assert.deepEqual(
    plantCopy.journal.ranges.map((range) => range.hours),
    [...JOURNAL_HOURS],
  );
  assert.equal(plantCopy.journal.shown(1), "1 alarm shown");
  assert.equal(plantCopy.journal.shown(200), "200 alarms shown");
});

test("the journal's signed-out message is the dismiss dialog's", () => {
  assert.equal(plantCopy.journal.signedOut, plantCopy.incidents.dismiss.signedOut);
  assert.equal(plantCopy.journal.signedOut, "Please sign in again.");
});

test("page titles, status labels and range labels come from the copy", () => {
  assert.equal(plantCopy.nav.group, "Plant");
  assert.equal(plantCopy.incidents.detail.pageTitle, "Incident");
  assert.deepEqual(plantCopy.incidents.statuses, { open: "Open", resolved: "Resolved", dismissed: "Dismissed" });
  assert.deepEqual(
    plantCopy.journal.ranges.map((range) => [range.hours, range.label]),
    [[24, "Last 24 h"], [168, "Last 7 d"]],
  );
  assert.equal(plantCopy.incidents.recentEmpty, `No incidents in the last ${INCIDENT_HISTORY_HOURS / 24} days.`);
  assert.equal(plantCopy.incidents.detail.notFoundTitle, "Incident not found");
});
