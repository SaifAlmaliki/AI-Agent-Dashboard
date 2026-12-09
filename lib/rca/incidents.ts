import type { components } from "@/lib/api/types";
import { INCIDENT_HISTORY_HOURS, INCIDENT_RANGE_HOURS } from "./ranges.ts";
import { firstParam, type SearchParam } from "./search-params.ts";

export { INCIDENT_HISTORY_HOURS, INCIDENT_RANGE_HOURS };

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

/** What marks a status besides its text (`plantCopy.incidents.statuses`), so it is never colour alone. */
export const INCIDENT_STATUS_META: Record<IncidentStatus, { icon: IncidentIconKey }> = {
  open: { icon: "circle-alert" },
  resolved: { icon: "circle-check" },
  dismissed: { icon: "ban" },
};

/** Detection counts as paused when rca-detect's last heartbeat is older than this (5 min). */
export const DETECTION_PAUSED_AFTER_MS = 300_000;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isUuid(value: string): boolean {
  return UUID.test(value);
}

/** "45 s", "4 min", "1 h 05 min". Fractions round down; negative and non-finite values (an unreadable start time) read "0 s". */
export function formatDuration(seconds: number): string {
  const total = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  if (total < 60) return `${total} s`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

function startedMs(incident: Incident): number {
  return Date.parse(incident.startedAt);
}

function newestFirst(list: Incident[]): Incident[] {
  return [...list].sort((a, b) => startedMs(b) - startedMs(a));
}

/** Incidents still running and not dismissed, newest first. The API leaves `endedAt` out as often as it sends null: both mean running. */
export function bannerIncidents(list: Incident[]): Incident[] {
  return newestFirst(list.filter((incident) => (incident.endedAt ?? null) === null && incident.status !== "dismissed"));
}

/** Replaces the incident with the same id (or adds it), newest first, optionally capped at `limit`. Returns a new array. */
export function upsertIncident(list: Incident[], item: Incident, limit?: number): Incident[] {
  const next = newestFirst([...list.filter((incident) => incident.id !== item.id), item]);
  return limit === undefined ? next : next.slice(0, limit);
}

/**
 * The twin's "now" in epoch ms: the newer of the server's source time and the freshest stacker, so a replay that is
 * weeks behind the wall clock still measures durations against its own time. Unparseable values are ignored; when none
 * can be read at all the wall clock is the best guess left (never 1970, which would turn every duration into years).
 * `elapsedMs` is the wall time since the server time was read; it only moves the server time forward.
 */
export function sourceNowMs(metaNowIso: string, states: Iterable<{ lastSeen: string | null }>, elapsedMs = 0): number {
  const server = Date.parse(metaNowIso);
  let now = Number.isNaN(server) ? null : server + elapsedMs;
  for (const state of states) {
    if (state.lastSeen === null) continue;
    const seen = Date.parse(state.lastSeen);
    if (!Number.isNaN(seen) && (now === null || seen > now)) now = seen;
  }
  return now ?? Date.now();
}

/**
 * `sourceNowMs` for a page that re-reads `meta.now` itself. In replay the polled `meta.now` is the source clock (it stands
 * still while the replay is paused and runs faster than the wall clock at 10x), so no wall time is added. In live mode
 * the source clock is the wall clock and `elapsedMs` (time since `metaNowIso` was read) moves it forward.
 */
export function sourceNowForMode(
  mode: "live" | "replay" | null,
  metaNowIso: string,
  states: Iterable<{ lastSeen: string | null }>,
  elapsedMs = 0,
): number {
  return sourceNowMs(metaNowIso, states, mode === "replay" ? 0 : elapsedMs);
}

/**
 * Wall time counted since `metaNow` was read (`measured.elapsedMs`), or 0 when the count belongs to an older server
 * time: right after a new meta poll the first render must start from the new time, not add the old elapsed time to it.
 */
export function elapsedFor(measured: { metaNow: string; elapsedMs: number }, metaNow: string): number {
  return measured.metaNow === metaNow ? measured.elapsedMs : 0;
}

/** What an incident list asks the API for (`GET /v1/incidents`). No `status` / `stacker` = any. */
export type IncidentQuery = { status?: IncidentStatus; stacker?: number; hours: number; limit: number };

/** The open incidents the banner shows: same query for the server render and for the re-read after a stream gap. */
export const OPEN_INCIDENTS_QUERY = { status: "open", hours: INCIDENT_HISTORY_HOURS, limit: 20 } as const satisfies IncidentQuery;

/**
 * Whether a page whose server read of the incidents failed still owes the "Couldn't load incidents." notice: it goes away
 * for good once a re-read through the BFF (after the stream's `hello`) has worked, because the list is then real again.
 */
export function showIncidentsLoadError(initialFailed: boolean, loaded: boolean): boolean {
  return initialFailed && !loaded;
}

/** BFF path for a list query, so the server render and the re-read after a stream gap ask the same question. */
export function incidentsUrl(query: IncidentQuery): string {
  const params = new URLSearchParams();
  if (query.status !== undefined) params.set("status", query.status);
  if (query.stacker !== undefined) params.set("stacker", String(query.stacker));
  params.set("hours", String(query.hours));
  params.set("limit", String(query.limit));
  return `/api/rca/incidents?${params}`;
}

const HOUR_MS = 3_600_000;

/**
 * Whether an incident belongs in the list for `query`, judged like the API: same status and stacker, and the incident
 * overlaps the last `hours` up to the source clock (`sourceNow`): running, or ended inside the window.
 * An unreadable `endedAt` keeps the incident.
 */
export function matchesIncidentFilter(item: Incident, query: Omit<IncidentQuery, "limit">, sourceNow: number): boolean {
  if (query.status !== undefined && item.status !== query.status) return false;
  if (query.stacker !== undefined && item.stacker !== query.stacker) return false;
  const ended = item.endedAt ?? null;
  return ended === null || !(Date.parse(ended) < sourceNow - query.hours * HOUR_MS);
}

/**
 * One live `incident` frame applied to a list: a match replaces or adds the incident (newest first, capped at the
 * query's limit); an incident that no longer matches (resolved in an "open" list, dismissed...) is removed.
 */
export function applyIncidentFrame(list: Incident[], item: Incident, query: IncidentQuery, sourceNow: number): Incident[] {
  if (matchesIncidentFilter(item, query, sourceNow)) return upsertIncident(list, item, query.limit);
  return list.filter((incident) => incident.id !== item.id);
}

/**
 * The list after a re-read: the fetched incidents with every `incident` frame that arrived since the stream's `hello`
 * applied on top, in arrival order (a frame can be newer than the answer, never the other way round). Returns a new array.
 */
export function reconcileIncidents(fetched: Incident[], frames: Incident[], query: IncidentQuery, sourceNow: number): Incident[] {
  return frames.reduce((list, item) => applyIncidentFrame(list, item, query, sourceNow), newestFirst(fetched));
}

const INCIDENT_STATUSES: readonly string[] = Object.keys(INCIDENT_STATUS_META);

export const INCIDENTS_PATH = "/dashboard/plant/incidents";

/** The detail page of one incident. */
export function incidentHref(id: string): string {
  return `${INCIDENTS_PATH}/${id}`;
}

/** A dismissal's reason must be 1 to this many characters once trimmed (the API's limit). */
export const DISMISS_REASON_MAX = 500;

/** Characters (code points) of the trimmed reason, as the server counts them; `.length` would count an emoji twice. */
export function dismissReasonLength(reason: string): number {
  return [...reason.trim()].length;
}

/** What the BFF's answer to a dismissal means for the dialog: it worked, someone was first (409), the session is gone (401), or it failed. */
export function dismissOutcome(status: number): "done" | "conflict" | "signed-out" | "error" {
  if (status === 200) return "done";
  if (status === 409) return "conflict";
  if (status === 401) return "signed-out";
  return "error";
}

export const DEFAULT_INCIDENT_HOURS = 168;
/** What the incident list page shows at most (the API's own default). */
export const INCIDENT_LIST_LIMIT = 100;

/** The list page's filter as the URL holds it. `status` undefined = any. */
export type IncidentView = { status?: IncidentStatus; stacker?: number; hours: number };

/**
 * Reads `status`, `stacker` and `hours` from the page's search params. Anything unknown falls back: any status,
 * the 7-day range, and the first RCA stacker (the pilot; none when the plant has no RCA stacker).
 */
export function parseIncidentView(
  params: { status?: SearchParam; stacker?: SearchParam; hours?: SearchParam },
  rcaStackers: readonly number[],
): IncidentView {
  const status = firstParam(params.status);
  const stacker = firstParam(params.stacker);
  const hours = firstParam(params.hours);
  const number = (raw: string | undefined) => (raw !== undefined && /^\d+$/.test(raw) ? Number(raw) : undefined);
  const wantedStacker = number(stacker);
  const wantedHours = number(hours);
  return {
    status: status !== undefined && INCIDENT_STATUSES.includes(status) ? (status as IncidentStatus) : undefined,
    stacker: wantedStacker !== undefined && rcaStackers.includes(wantedStacker) ? wantedStacker : rcaStackers[0],
    hours: wantedHours !== undefined && (INCIDENT_RANGE_HOURS as readonly number[]).includes(wantedHours) ? wantedHours : DEFAULT_INCIDENT_HOURS,
  };
}

/** The list page's URL for a filter. Defaults (any status, 7 days, the pilot stacker) are left out so links stay short. */
export function incidentsHref(view: IncidentView, pilot: number | undefined): string {
  const params = new URLSearchParams();
  if (view.status !== undefined) params.set("status", view.status);
  if (view.stacker !== undefined && view.stacker !== pilot) params.set("stacker", String(view.stacker));
  if (view.hours !== DEFAULT_INCIDENT_HOURS) params.set("hours", String(view.hours));
  const query = params.toString();
  return query === "" ? INCIDENTS_PATH : `${INCIDENTS_PATH}?${query}`;
}

/**
 * True when `meta.detectLastSeen` is missing, unreadable or more than 5 minutes older than `meta.serverNow`.
 * Both are rca-api's WALL clock (the heartbeat's arrival time and the moment `/v1/meta` was answered), so the judgment
 * never reads the browser's clock, which may be off, and never the source clock: in replay mode that one is weeks
 * behind and would flip the answer permanently.
 */
export function isDetectionPaused(detectLastSeen: string | null, serverNow: string): boolean {
  if (detectLastSeen === null) return true;
  const seen = Date.parse(detectLastSeen);
  const now = Date.parse(serverNow);
  if (Number.isNaN(seen) || Number.isNaN(now)) return true;
  return now - seen > DETECTION_PAUSED_AFTER_MS;
}
