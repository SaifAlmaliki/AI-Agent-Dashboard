import assert from "node:assert/strict";
import { test } from "node:test";
import { INCIDENT_HISTORY_HOURS } from "./ranges.ts";
import {
  applyIncidentFrame,
  bannerIncidents,
  formatDuration,
  INCIDENT_RANGE_HOURS,
  INCIDENT_STATUS_META,
  INCIDENTS_PATH,
  DEFAULT_INCIDENT_HOURS,
  DISMISS_REASON_MAX,
  dismissOutcome,
  dismissReasonLength,
  elapsedFor,
  incidentHref,
  incidentsHref,
  incidentsUrl,
  isDetectionPaused,
  isUuid,
  matchesIncidentFilter,
  OPEN_INCIDENTS_QUERY,
  parseIncidentView,
  reconcileIncidents,
  showIncidentsLoadError,
  sourceNowForMode,
  sourceNowMs,
  upsertIncident,
  type Incident,
  type IncidentQuery,
} from "./incidents.ts";

function incident(id: string, startedAt: string, extra: Partial<Incident> = {}): Incident {
  return {
    id,
    stacker: 7,
    startedAt: startedAt,
    endedAt: null,
    status: "open",
    title: "Stacker 7 stopped",
    downtimeS: 0,
    stopCount: 1,
    manual: false,
    source: "replay",
    ...extra,
  };
}

test("bannerIncidents keeps running, non-dismissed incidents, newest first", () => {
  const list = [
    incident("a", "2026-11-19T10:00:00Z"),
    incident("b", "2026-11-19T11:00:00Z"),
    incident("c", "2026-11-19T12:00:00Z", { endedAt: "2026-11-19T12:05:00Z", status: "resolved" }),
    incident("d", "2026-11-19T13:00:00Z", { status: "dismissed" }),
  ];
  assert.deepEqual(bannerIncidents(list).map((i) => i.id), ["b", "a"]);
  assert.equal(list.length, 4, "the input is not changed");
});

test("bannerIncidents treats a missing endedAt like null", () => {
  const { endedAt: _omitted, ...withoutEnd } = incident("a", "2026-11-19T10:00:00Z");
  void _omitted;
  assert.deepEqual(bannerIncidents([withoutEnd as Incident]).map((i) => i.id), ["a"]);
  assert.deepEqual(bannerIncidents([incident("a", "2026-11-19T10:00:00Z", { endedAt: undefined })]).map((i) => i.id), ["a"]);
});

test("upsertIncident replaces by id, adds new ones and sorts newest first", () => {
  const list = [incident("a", "2026-11-19T10:00:00Z"), incident("b", "2026-11-19T11:00:00Z")];
  const resolved = incident("a", "2026-11-19T10:00:00Z", { status: "resolved", endedAt: "2026-11-19T10:03:00Z" });
  const next = upsertIncident(list, resolved);
  assert.deepEqual(next.map((i) => i.id), ["b", "a"]);
  assert.equal(next[1].status, "resolved");
  assert.equal(list[0].status, "open", "the input is not changed");

  const added = upsertIncident(next, incident("c", "2026-11-19T12:00:00Z"));
  assert.deepEqual(added.map((i) => i.id), ["c", "b", "a"]);
});

test("upsertIncident keeps at most `limit` incidents", () => {
  const list = [incident("a", "2026-11-19T10:00:00Z"), incident("b", "2026-11-19T11:00:00Z")];
  assert.deepEqual(upsertIncident(list, incident("c", "2026-11-19T12:00:00Z"), 2).map((i) => i.id), ["c", "b"]);
  assert.deepEqual(upsertIncident(list, incident("z", "2026-11-19T09:00:00Z"), 2).map((i) => i.id), ["b", "a"]);
  assert.equal(upsertIncident(list, incident("c", "2026-11-19T12:00:00Z")).length, 3);
});

test("formatDuration", () => {
  assert.equal(formatDuration(45), "45 s");
  assert.equal(formatDuration(240), "4 min");
  assert.equal(formatDuration(3900), "1 h 05 min");
  assert.equal(formatDuration(0), "0 s");
  assert.equal(formatDuration(59.9), "59 s");
  assert.equal(formatDuration(3600), "1 h 00 min");
  assert.equal(formatDuration(-5), "0 s");
});

test("the load-error notice stays only until a re-read has worked", () => {
  assert.equal(showIncidentsLoadError(true, false), true);
  assert.equal(showIncidentsLoadError(true, true), false);
  assert.equal(showIncidentsLoadError(false, false), false);
  assert.equal(showIncidentsLoadError(false, true), false);
});

test("formatDuration edges: boundaries, long stops and values that are not durations", () => {
  assert.equal(formatDuration(60), "1 min");
  assert.equal(formatDuration(3599), "59 min");
  assert.equal(formatDuration(3659.9), "1 h 00 min");
  assert.equal(formatDuration(86399), "23 h 59 min");
  assert.equal(formatDuration(100_000), "27 h 46 min");
  assert.equal(formatDuration(Number.NaN), "0 s");
  assert.equal(formatDuration(Number.POSITIVE_INFINITY), "0 s");
  assert.equal(formatDuration(Number.NEGATIVE_INFINITY), "0 s");
});

test("isUuid edges: empty, wrong length, no hyphens, braces, non-hex, trailing newline", () => {
  assert.equal(isUuid(""), false);
  assert.equal(isUuid("0b7c1c1e2f4a5d6b8c9d0e1f2a3b4c5d"), false);
  assert.equal(isUuid("{0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d}"), false);
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5"), false);
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5dd"), false);
  assert.equal(isUuid("0g7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"), false);
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d\n"), false);
});

test("elapsedFor only counts wall time measured against the server time it was measured for", () => {
  const measured = { metaNow: "2026-11-19T10:00:00Z", elapsedMs: 25_000 };
  assert.equal(elapsedFor(measured, "2026-11-19T10:00:00Z"), 25_000);
  // A new meta poll arrived: the old elapsed time belongs to the old server time, so the first render after it starts at zero.
  assert.equal(elapsedFor(measured, "2026-11-19T10:00:30Z"), 0);
});

test("sourceNowMs falls back to the wall clock when nothing it was given can be read", () => {
  const before = Date.now();
  const none = sourceNowMs("garbage", []);
  const unreadable = sourceNowMs("", [{ lastSeen: "also garbage" }, { lastSeen: null }], 5000);
  const after = Date.now();
  assert.ok(none >= before && none <= after, `fell back to Date.now(): ${none}`);
  assert.ok(unreadable >= before && unreadable <= after, `fell back to Date.now(): ${unreadable}`);
  const stacker = Date.parse("2026-11-19T10:00:30Z");
  assert.equal(sourceNowMs("garbage", [{ lastSeen: "2026-11-19T10:00:30Z" }]), stacker);
});

test("sourceNowMs is the newer of the server time and the freshest stacker", () => {
  const server = "2026-11-19T10:00:00Z";
  const serverMs = Date.parse(server);
  assert.equal(sourceNowMs(server, []), serverMs);
  assert.equal(sourceNowMs(server, [{ lastSeen: null }, { lastSeen: "2026-11-19T09:00:00Z" }]), serverMs);
  assert.equal(sourceNowMs(server, [{ lastSeen: "2026-11-19T10:00:30Z" }, { lastSeen: null }]), Date.parse("2026-11-19T10:00:30Z"));
  assert.equal(sourceNowMs(server, [{ lastSeen: "garbage" }]), serverMs);
});

test("sourceNowMs moves the server time forward by the elapsed wall time", () => {
  const server = "2026-11-19T10:00:00Z";
  const serverMs = Date.parse(server);
  assert.equal(sourceNowMs(server, [], 5000), serverMs + 5000);
  assert.equal(sourceNowMs(server, [{ lastSeen: "2026-11-19T10:00:02Z" }], 5000), serverMs + 5000);
  assert.equal(sourceNowMs(server, [{ lastSeen: "2026-11-19T10:01:00Z" }], 5000), Date.parse("2026-11-19T10:01:00Z"));
  assert.equal(sourceNowMs(server, [], 0), serverMs);
});

test("sourceNowForMode adds wall time in live mode", () => {
  const server = "2026-11-19T10:00:00Z";
  const serverMs = Date.parse(server);
  assert.equal(sourceNowForMode("live", server, [], 5000), serverMs + 5000);
  assert.equal(sourceNowForMode(null, server, [], 5000), serverMs + 5000, "unknown mode behaves like live");
});

test("sourceNowForMode in replay uses the polled time as it is, so a frozen meta.now gives a constant duration", () => {
  const server = "2026-11-19T10:00:00Z";
  const serverMs = Date.parse(server);
  const startedAt = Date.parse("2026-11-19T09:58:00Z");
  const durations = [0, 5000, 60_000, 3_600_000].map((elapsed) => sourceNowForMode("replay", server, [], elapsed) - startedAt);
  assert.deepEqual(durations, [120_000, 120_000, 120_000, 120_000]);
  assert.equal(sourceNowForMode("replay", server, [], 60_000), serverMs);
  assert.equal(
    sourceNowForMode("replay", server, [{ lastSeen: "2026-11-19T10:00:04Z" }], 60_000),
    Date.parse("2026-11-19T10:00:04Z"),
    "a stacker that was seen later still moves the clock forward",
  );
});

const NOW = Date.parse("2026-11-19T12:00:00Z");
const ANY: IncidentQuery = { hours: 168, limit: 100 };
const ALL_OPEN = OPEN_INCIDENTS_QUERY;

test("matchesIncidentFilter checks status and stacker", () => {
  const open = incident("a", "2026-11-19T11:00:00Z");
  const resolved = incident("b", "2026-11-19T11:00:00Z", { status: "resolved", endedAt: "2026-11-19T11:05:00Z" });
  assert.equal(matchesIncidentFilter(open, ANY, NOW), true);
  assert.equal(matchesIncidentFilter(open, { ...ANY, status: "open" }, NOW), true);
  assert.equal(matchesIncidentFilter(resolved, { ...ANY, status: "open" }, NOW), false);
  assert.equal(matchesIncidentFilter(resolved, { ...ANY, status: "resolved" }, NOW), true);
  assert.equal(matchesIncidentFilter(open, { ...ANY, stacker: 7 }, NOW), true);
  assert.equal(matchesIncidentFilter(open, { ...ANY, stacker: 8 }, NOW), false);
});

test("matchesIncidentFilter keeps incidents that overlap the window, like the API", () => {
  const filter = { ...ANY, hours: 24 };
  const ended = (iso: string, extra: Partial<Incident> = {}) => incident("a", "2026-11-10T00:00:00Z", { endedAt: iso, status: "resolved", ...extra });
  assert.equal(matchesIncidentFilter(incident("a", "2026-11-19T11:59:00Z"), filter, NOW), true, "started inside");
  assert.equal(matchesIncidentFilter(incident("a", "2026-11-10T00:00:00Z"), filter, NOW), true, "still running, started long before");
  assert.equal(matchesIncidentFilter(ended("2026-11-18T12:00:00Z"), filter, NOW), true, "ended exactly at the window start");
  assert.equal(matchesIncidentFilter(ended("2026-11-18T11:59:59Z"), filter, NOW), false, "ended before the window");
  assert.equal(matchesIncidentFilter(incident("a", "2026-11-10T00:00:00Z", { endedAt: undefined }), filter, NOW), true, "undefined endedAt is running");
});

test("applyIncidentFrame upserts a match and removes an incident that stopped matching", () => {
  const list = [incident("a", "2026-11-19T10:00:00Z"), incident("b", "2026-11-19T11:00:00Z")];
  const resolved = incident("a", "2026-11-19T10:00:00Z", { status: "resolved", endedAt: "2026-11-19T10:03:00Z" });
  assert.deepEqual(applyIncidentFrame(list, resolved, ALL_OPEN, NOW).map((i) => i.id), ["b"], "no longer open: removed");
  assert.deepEqual(applyIncidentFrame(list, resolved, ANY, NOW).map((i) => i.id), ["b", "a"]);
  assert.equal(applyIncidentFrame(list, resolved, ANY, NOW)[1].status, "resolved");
  assert.deepEqual(applyIncidentFrame(list, incident("z", "2026-11-19T11:30:00Z", { stacker: 9 }), { ...ANY, stacker: 7 }, NOW), list, "other stacker: ignored");
  assert.deepEqual(applyIncidentFrame(list, incident("c", "2026-11-19T11:30:00Z"), ANY, NOW).map((i) => i.id), ["c", "b", "a"]);
  assert.equal(list.length, 2, "the input is not changed");
});

test("applyIncidentFrame keeps at most `limit` incidents", () => {
  const list = [incident("a", "2026-11-19T10:00:00Z"), incident("b", "2026-11-19T11:00:00Z")];
  const next = applyIncidentFrame(list, incident("c", "2026-11-19T11:30:00Z"), { ...ANY, limit: 2 }, NOW);
  assert.deepEqual(next.map((i) => i.id), ["c", "b"]);
});

test("reconcileIncidents replaces the list with the fetched one", () => {
  const stale = incident("gone", "2026-11-19T10:00:00Z");
  const fetched = [incident("a", "2026-11-19T11:00:00Z"), incident("b", "2026-11-19T12:00:00Z")];
  const next = reconcileIncidents(fetched, [], ANY, NOW);
  assert.deepEqual(next.map((i) => i.id), ["b", "a"], "newest first");
  assert.ok(!next.some((i) => i.id === stale.id));
  assert.deepEqual(reconcileIncidents([], [], ANY, NOW), []);
});

test("reconcileIncidents applies frames that arrived during the fetch on top, in order", () => {
  const fetched = [incident("a", "2026-11-19T11:00:00Z")];
  const frames = [
    incident("c", "2026-11-19T13:00:00Z"),
    incident("a", "2026-11-19T11:00:00Z", { status: "resolved", endedAt: "2026-11-19T11:05:00Z" }),
  ];
  const next = reconcileIncidents(fetched, frames, ANY, NOW);
  assert.deepEqual(next.map((i) => i.id), ["c", "a"]);
  assert.equal(next.find((i) => i.id === "a")?.status, "resolved");
  assert.deepEqual(bannerIncidents(next).map((i) => i.id), ["c"]);
  assert.equal(fetched[0].status, "open", "the input is not changed");
  const twice = reconcileIncidents(fetched, [incident("a", "2026-11-19T11:00:00Z", { status: "dismissed" }), frames[1]], ANY, NOW);
  assert.equal(twice.find((i) => i.id === "a")?.status, "resolved", "the last frame wins");
});

test("reconcileIncidents drops a fetched incident that a later frame moved out of the filter", () => {
  const fetched = [incident("a", "2026-11-19T11:00:00Z"), incident("b", "2026-11-19T11:30:00Z")];
  const frames = [incident("a", "2026-11-19T11:00:00Z", { status: "dismissed" })];
  assert.deepEqual(reconcileIncidents(fetched, frames, ALL_OPEN, NOW).map((i) => i.id), ["b"]);
});

test("incidentsUrl asks the BFF with the filter, leaving out what is not set", () => {
  assert.equal(incidentsUrl(OPEN_INCIDENTS_QUERY), "/api/rca/incidents?status=open&hours=720&limit=20");
  assert.equal(incidentsUrl({ stacker: 7, hours: 24, limit: 100 }), "/api/rca/incidents?stacker=7&hours=24&limit=100");
  assert.equal(incidentsUrl({ status: "resolved", stacker: 8, hours: 168, limit: 5 }), "/api/rca/incidents?status=resolved&stacker=8&hours=168&limit=5");
  assert.deepEqual(OPEN_INCIDENTS_QUERY, { status: "open", hours: INCIDENT_HISTORY_HOURS, limit: 20 });
});

test("parseIncidentView reads the URL and falls back for anything invalid", () => {
  assert.deepEqual(parseIncidentView({}, [7]), { status: undefined, stacker: 7, hours: 168 });
  assert.deepEqual(parseIncidentView({ status: "resolved", stacker: "8", hours: "24" }, [7, 8]), { status: "resolved", stacker: 8, hours: 24 });
  assert.deepEqual(parseIncidentView({ status: "bogus", stacker: "abc", hours: "5" }, [7]), { status: undefined, stacker: 7, hours: 168 });
  assert.deepEqual(parseIncidentView({ status: "toString", stacker: "-1", hours: "1e3" }, [7]), { status: undefined, stacker: 7, hours: 168 });
  assert.equal(parseIncidentView({ stacker: "9" }, [7]).stacker, 7, "outside the pilot scope");
  assert.equal(parseIncidentView({ stacker: "07" }, [7]).stacker, 7);
  assert.equal(parseIncidentView({ hours: "720" }, [7]).hours, 720);
  assert.equal(parseIncidentView({ hours: "030" }, [7]).hours, 168, "only the listed ranges");
  assert.equal(parseIncidentView({ stacker: "7" }, []).stacker, undefined, "no RCA stacker: all stackers");
  assert.deepEqual(parseIncidentView({ status: ["open", "resolved"], hours: ["24"] }, [7]), { status: "open", stacker: 7, hours: 24 }, "a repeated parameter uses the first value");
});

test("incidentHref is the detail page of one incident", () => {
  assert.equal(incidentHref("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"), "/dashboard/plant/incidents/0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d");
  assert.equal(incidentHref("a"), `${INCIDENTS_PATH}/a`);
});

test("the list ranges are 24 h, 7 d and 30 d, and the default is one of them", () => {
  assert.deepEqual([...INCIDENT_RANGE_HOURS], [24, 168, 720]);
  assert.ok(INCIDENT_RANGE_HOURS.includes(DEFAULT_INCIDENT_HOURS));
});

test("incidentsHref keeps the other filters and leaves out defaults", () => {
  const base = "/dashboard/plant/incidents";
  assert.equal(incidentsHref({ hours: 168, stacker: 7 }, 7), base);
  assert.equal(incidentsHref({ status: "open", hours: 168, stacker: 7 }, 7), `${base}?status=open`);
  assert.equal(incidentsHref({ status: "open", hours: 720, stacker: 7 }, 7), `${base}?status=open&hours=720`);
  assert.equal(incidentsHref({ hours: 24, stacker: 8 }, 7), `${base}?stacker=8&hours=24`);
  assert.equal(incidentsHref({ status: "dismissed", hours: 24, stacker: undefined }, undefined), `${base}?status=dismissed&hours=24`);
});

test("isDetectionPaused judges the heartbeat against the server's own wall time, never the browser's", () => {
  const server = (ms: number) => new Date(ms).toISOString();
  assert.equal(isDetectionPaused(null, server(0)), true);
  assert.equal(isDetectionPaused(server(0), server(300_001)), true);
  assert.equal(isDetectionPaused(server(0), server(300_000)), false);
  assert.equal(isDetectionPaused(server(1_000), server(1_000)), false);
  assert.equal(isDetectionPaused("garbage", server(1_000)), true);
  assert.equal(isDetectionPaused(server(0), "garbage"), true);
});

test("isDetectionPaused ignores Date.now()", (t) => {
  const heartbeat = "2026-12-09T10:00:00Z";
  const serverNow = "2026-12-09T10:01:00Z";
  for (const browserClock of [0, Date.parse(heartbeat) + 3_600_000]) {
    t.mock.method(Date, "now", () => browserClock);
    assert.equal(isDetectionPaused(heartbeat, serverNow), false, `a browser clock of ${browserClock}`);
  }
});
test("isUuid", () => {
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"), true);
  assert.equal(isUuid("0B7C1C1E-2F4A-5D6B-8C9D-0E1F2A3B4C5D"), true);
  assert.equal(isUuid("x"), false);
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d/"), false);
  assert.equal(isUuid(" 0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"), false);
});

test("every incident status has its own icon key", () => {
  assert.deepEqual(Object.keys(INCIDENT_STATUS_META).sort(), ["dismissed", "open", "resolved"]);
  assert.equal(new Set(Object.values(INCIDENT_STATUS_META).map((m) => m.icon)).size, 3, "status is never colour alone");
});

test("dismissReasonLength counts the trimmed text", () => {
  assert.equal(DISMISS_REASON_MAX, 500);
  assert.equal(dismissReasonLength("  test \n"), 4);
  assert.equal(dismissReasonLength("   "), 0);
  assert.equal(dismissReasonLength("x".repeat(500)), 500);
  // characters, not UTF-16 units: the server counts code points, so 500 emoji are still allowed
  assert.equal(dismissReasonLength("😀".repeat(500)), 500);
  assert.equal(dismissReasonLength("😀".repeat(501)), 501);
});

test("dismissOutcome: 200 done, 409 conflict, 401 signed out, anything else an error", () => {
  assert.equal(dismissOutcome(200), "done");
  assert.equal(dismissOutcome(409), "conflict");
  assert.equal(dismissOutcome(401), "signed-out");
  for (const status of [400, 404, 413, 422, 500, 502, 503]) assert.equal(dismissOutcome(status), "error", String(status));
});
