import assert from "node:assert/strict";
import { test } from "node:test";
import {
  bannerIncidents,
  formatDuration,
  INCIDENT_STATUS_META,
  isDetectionPaused,
  isUuid,
  OPEN_INCIDENTS_QUERY,
  openIncidentsUrl,
  reconcileIncidents,
  sourceNowForMode,
  sourceNowMs,
  upsertIncident,
  type Incident,
} from "./incidents.ts";

function incident(id: string, startedAt: string, extra: Partial<Incident> = {}): Incident {
  return {
    id,
    stacker: 7,
    started_at: startedAt,
    ended_at: null,
    status: "open",
    title: "Stacker 7 stopped",
    downtime_s: 0,
    stop_count: 1,
    manual: false,
    source: "replay",
    ...extra,
  };
}

test("bannerIncidents keeps running, non-dismissed incidents, newest first", () => {
  const list = [
    incident("a", "2026-11-19T10:00:00Z"),
    incident("b", "2026-11-19T11:00:00Z"),
    incident("c", "2026-11-19T12:00:00Z", { ended_at: "2026-11-19T12:05:00Z", status: "resolved" }),
    incident("d", "2026-11-19T13:00:00Z", { status: "dismissed" }),
  ];
  assert.deepEqual(bannerIncidents(list).map((i) => i.id), ["b", "a"]);
  assert.equal(list.length, 4, "the input is not changed");
});

test("bannerIncidents treats a missing ended_at like null", () => {
  const { ended_at: _omitted, ...withoutEnd } = incident("a", "2026-11-19T10:00:00Z");
  void _omitted;
  assert.deepEqual(bannerIncidents([withoutEnd as Incident]).map((i) => i.id), ["a"]);
  assert.deepEqual(bannerIncidents([incident("a", "2026-11-19T10:00:00Z", { ended_at: undefined })]).map((i) => i.id), ["a"]);
});

test("upsertIncident replaces by id, adds new ones and sorts newest first", () => {
  const list = [incident("a", "2026-11-19T10:00:00Z"), incident("b", "2026-11-19T11:00:00Z")];
  const resolved = incident("a", "2026-11-19T10:00:00Z", { status: "resolved", ended_at: "2026-11-19T10:03:00Z" });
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

test("sourceNowMs is the newer of the server time and the freshest stacker", () => {
  const server = "2026-11-19T10:00:00Z";
  const serverMs = Date.parse(server);
  assert.equal(sourceNowMs(server, []), serverMs);
  assert.equal(sourceNowMs(server, [{ last_seen: null }, { last_seen: "2026-11-19T09:00:00Z" }]), serverMs);
  assert.equal(sourceNowMs(server, [{ last_seen: "2026-11-19T10:00:30Z" }, { last_seen: null }]), Date.parse("2026-11-19T10:00:30Z"));
  assert.equal(sourceNowMs(server, [{ last_seen: "garbage" }]), serverMs);
});

test("sourceNowMs moves the server time forward by the elapsed wall time", () => {
  const server = "2026-11-19T10:00:00Z";
  const serverMs = Date.parse(server);
  assert.equal(sourceNowMs(server, [], 5000), serverMs + 5000);
  assert.equal(sourceNowMs(server, [{ last_seen: "2026-11-19T10:00:02Z" }], 5000), serverMs + 5000);
  assert.equal(sourceNowMs(server, [{ last_seen: "2026-11-19T10:01:00Z" }], 5000), Date.parse("2026-11-19T10:01:00Z"));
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
    sourceNowForMode("replay", server, [{ last_seen: "2026-11-19T10:00:04Z" }], 60_000),
    Date.parse("2026-11-19T10:00:04Z"),
    "a stacker that was seen later still moves the clock forward",
  );
});

test("reconcileIncidents replaces the list with the fetched one", () => {
  const stale = incident("gone", "2026-11-19T10:00:00Z");
  const fetched = [incident("a", "2026-11-19T11:00:00Z"), incident("b", "2026-11-19T12:00:00Z")];
  const next = reconcileIncidents(fetched, []);
  assert.deepEqual(next.map((i) => i.id), ["b", "a"], "newest first");
  assert.ok(!next.some((i) => i.id === stale.id));
  assert.deepEqual(reconcileIncidents([], []), []);
});

test("reconcileIncidents applies frames that arrived during the fetch on top, in order", () => {
  const fetched = [incident("a", "2026-11-19T11:00:00Z")];
  const frames = [
    incident("c", "2026-11-19T13:00:00Z"),
    incident("a", "2026-11-19T11:00:00Z", { status: "resolved", ended_at: "2026-11-19T11:05:00Z" }),
  ];
  const next = reconcileIncidents(fetched, frames);
  assert.deepEqual(next.map((i) => i.id), ["c", "a"]);
  assert.equal(next.find((i) => i.id === "a")?.status, "resolved");
  assert.deepEqual(bannerIncidents(next).map((i) => i.id), ["c"]);
  assert.equal(fetched[0].status, "open", "the input is not changed");
  const twice = reconcileIncidents(fetched, [incident("a", "2026-11-19T11:00:00Z", { status: "dismissed" }), frames[1]]);
  assert.equal(twice.find((i) => i.id === "a")?.status, "resolved", "the last frame wins");
});

test("openIncidentsUrl asks the BFF for the open incidents of the last 30 days", () => {
  assert.equal(openIncidentsUrl(), "/api/rca/incidents?status=open&hours=720&limit=20");
  assert.deepEqual(OPEN_INCIDENTS_QUERY, { status: "open", hours: 720, limit: 20 });
});

test("isDetectionPaused", () => {
  assert.equal(isDetectionPaused(null, 0), true);
  assert.equal(isDetectionPaused(new Date(0).toISOString(), 300_001), true);
  assert.equal(isDetectionPaused(new Date(0).toISOString(), 300_000), false);
  assert.equal(isDetectionPaused(new Date(1_000).toISOString(), 1_000), false);
  assert.equal(isDetectionPaused("garbage", 1_000), true);
});

test("isUuid", () => {
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"), true);
  assert.equal(isUuid("0B7C1C1E-2F4A-5D6B-8C9D-0E1F2A3B4C5D"), true);
  assert.equal(isUuid("x"), false);
  assert.equal(isUuid("0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d/"), false);
  assert.equal(isUuid(" 0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"), false);
});

test("every incident status has a label and an icon key", () => {
  assert.deepEqual(Object.keys(INCIDENT_STATUS_META).sort(), ["dismissed", "open", "resolved"]);
  assert.equal(INCIDENT_STATUS_META.open.label, "Open");
  assert.equal(INCIDENT_STATUS_META.resolved.label, "Resolved");
  assert.equal(INCIDENT_STATUS_META.dismissed.label, "Dismissed");
  assert.equal(new Set(Object.values(INCIDENT_STATUS_META).map((m) => m.icon)).size, 3, "status is never colour alone");
});
