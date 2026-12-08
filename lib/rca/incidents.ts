import type { components } from "./api-types.ts";

// Client-safe: no React, no server imports. Types come from the generated contract.
export type Incident = components["schemas"]["Incident"];
export type Stop = components["schemas"]["Stop"];
export type Anomaly = components["schemas"]["Anomaly"];
export type IncidentDetail = components["schemas"]["IncidentDetail"];
export type TimelineItem = components["schemas"]["TimelineItem"];
export type JournalAlarm = components["schemas"]["JournalAlarm"];
export type IncidentStatus = Incident["status"];

/** Keys, not components, so this file loads without React; `components/plant/incident-status-badge.tsx` maps them to lucide icons. */
export type IncidentIconKey = "circle-alert" | "circle-check" | "ban";

export const INCIDENT_STATUS_META: Record<IncidentStatus, { label: "Open" | "Resolved" | "Dismissed"; icon: IncidentIconKey }> = {
  open: { label: "Open", icon: "circle-alert" },
  resolved: { label: "Resolved", icon: "circle-check" },
  dismissed: { label: "Dismissed", icon: "ban" },
};

/** Detection counts as paused when rca-detect's last heartbeat is older than this (5 min). */
export const DETECTION_PAUSED_AFTER_MS = 300_000;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isUuid(value: string): boolean {
  return UUID.test(value);
}

/** "45 s", "4 min", "1 h 05 min". Fractions and negative values round down to zero. */
export function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  if (total < 60) return `${total} s`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

function startedMs(incident: Incident): number {
  return Date.parse(incident.started_at);
}

function newestFirst(list: Incident[]): Incident[] {
  return [...list].sort((a, b) => startedMs(b) - startedMs(a));
}

/** Incidents still running and not dismissed, newest first. The API leaves `ended_at` out as often as it sends null: both mean running. */
export function bannerIncidents(list: Incident[]): Incident[] {
  return newestFirst(list.filter((incident) => (incident.ended_at ?? null) === null && incident.status !== "dismissed"));
}

/** Replaces the incident with the same id (or adds it), newest first, optionally capped at `limit`. Returns a new array. */
export function upsertIncident(list: Incident[], item: Incident, limit?: number): Incident[] {
  const next = newestFirst([...list.filter((incident) => incident.id !== item.id), item]);
  return limit === undefined ? next : next.slice(0, limit);
}

/**
 * The twin's "now" in epoch ms: the newer of the server's source time and the freshest stacker, so a replay that is
 * weeks behind the wall clock still measures durations against its own time. Unparseable values are ignored.
 * `elapsedMs` is the wall time since the server time was read; it only moves the server time forward.
 */
export function sourceNowMs(serverNowIso: string, states: Iterable<{ last_seen: string | null }>, elapsedMs = 0): number {
  let now = Date.parse(serverNowIso);
  now = Number.isNaN(now) ? 0 : now + elapsedMs;
  for (const state of states) {
    if (state.last_seen === null) continue;
    const seen = Date.parse(state.last_seen);
    if (!Number.isNaN(seen) && seen > now) now = seen;
  }
  return now;
}

/**
 * `sourceNowMs` for a page that re-reads `meta.now` itself. In replay the polled `meta.now` is the source clock (it stands
 * still while the replay is paused and runs faster than the wall clock at 10x), so no wall time is added. In live mode
 * the source clock is the wall clock and `elapsedMs` (time since `serverNowIso` was read) moves it forward.
 */
export function sourceNowForMode(
  mode: "live" | "replay" | null,
  serverNowIso: string,
  states: Iterable<{ last_seen: string | null }>,
  elapsedMs = 0,
): number {
  return sourceNowMs(serverNowIso, states, mode === "replay" ? 0 : elapsedMs);
}

/** The open incidents the banner shows: same query for the server render and for the re-read after a stream gap. */
export const OPEN_INCIDENTS_QUERY = { status: "open", hours: 720, limit: 20 } as const;

/** BFF path of `OPEN_INCIDENTS_QUERY`. */
export function openIncidentsUrl(): string {
  const { status, hours, limit } = OPEN_INCIDENTS_QUERY;
  return `/api/rca/incidents?status=${status}&hours=${hours}&limit=${limit}`;
}

/**
 * The list after a re-read: the fetched incidents with every `incident` frame that arrived since the stream's `hello`
 * applied on top, in arrival order (a frame can be newer than the answer, never the other way round). Returns a new array.
 */
export function reconcileIncidents(fetched: Incident[], frames: Incident[]): Incident[] {
  return frames.reduce((list, item) => upsertIncident(list, item), newestFirst(fetched));
}

/**
 * True when `meta.detect_last_seen` is missing, unreadable or older than 5 minutes.
 * `detect_last_seen` is rca-api's WALL clock (the heartbeat arrival time), so `nowMs` must be wall time (`Date.now()`),
 * never `sourceNowMs(...)`: in replay mode the source clock is weeks behind and would flip the answer permanently.
 */
export function isDetectionPaused(lastSeenIso: string | null, nowMs: number): boolean {
  if (lastSeenIso === null) return true;
  const seen = Date.parse(lastSeenIso);
  if (Number.isNaN(seen)) return true;
  return nowMs - seen > DETECTION_PAUSED_AFTER_MS;
}
