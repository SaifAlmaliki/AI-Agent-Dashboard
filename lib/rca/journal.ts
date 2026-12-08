import type { JournalAlarm } from "./incidents.ts";
import { JOURNAL_HOURS } from "./ranges.ts";
import { firstParam, type SearchParam } from "./search-params.ts";
import { STATION_ORDER } from "./timeline.ts";

// Client-safe: no React, no server imports.
export const JOURNAL_PATH = "/dashboard/plant/alarms";
export const JOURNAL_LIMIT = 200;
export const JOURNAL_Q_MAX = 100;
export { JOURNAL_HOURS };
export const JOURNAL_TYPES = ["alarm", "warning", "info"] as const;
export const JOURNAL_STATIONS = STATION_ORDER;

export type JournalQuery = {
  scope: "pilot" | "all";
  station?: string;
  type?: JournalAlarm["alert_type"];
  q?: string;
  showIgnored: boolean;
  hours: (typeof JOURNAL_HOURS)[number];
};

/** The page's URL params as a query: anything unknown falls back to its default (pilot stacker, all stations and types, ignored shown, 24 h). */
export function parseJournalParams(params: Record<string, SearchParam>): JournalQuery {
  const station = firstParam(params.station);
  const type = firstParam(params.type);
  const hours = Number(firstParam(params.hours));
  const q = Array.from(firstParam(params.q)?.trim() ?? "").slice(0, JOURNAL_Q_MAX).join("").trim();
  return {
    scope: firstParam(params.scope) === "all" ? "all" : "pilot",
    station: JOURNAL_STATIONS.find((known) => known === station),
    type: JOURNAL_TYPES.find((known) => known === type),
    q: q ? q : undefined,
    // An unticked checkbox sends nothing, so the form adds a hidden `ignored=0` after it: ticked sends `1` then `0`, and the first value wins.
    showIgnored: firstParam(params.ignored) !== "0",
    hours: JOURNAL_HOURS.find((known) => known === hours) ?? JOURNAL_HOURS[0],
  };
}

/** The `/v1/alarms` parameters for `query`. `before` is the last row's `timestamp` as the server sent it: never pass it through a Date (that cuts microseconds). */
export function journalApiParams(query: JournalQuery, pilot: number | undefined, before?: string) {
  return {
    stacker: query.scope === "pilot" ? pilot : undefined,
    hours: query.hours,
    type: query.type,
    station: query.station,
    q: query.q,
    include_ignored: query.showIgnored,
    before,
    limit: JOURNAL_LIMIT,
  };
}

/** `journalApiParams` as a query string, for the BFF. */
export function journalApiQuery(query: JournalQuery, pilot: number | undefined, before?: string): string {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(journalApiParams(query, pilot, before))) {
    if (value !== undefined) search.set(name, String(value));
  }
  return search.toString();
}

/** Identity of a row: the API has no id, and the same alarm comes back when a page repeats its tied rows. */
export function alarmKey(a: JournalAlarm): string {
  return `${a.event_id}|${a.alert_number}|${a.state}|${a.timestamp}`;
}

/** Negative when `a` is newer than `b` (newest first). Milliseconds from Date, then the microseconds Date drops. */
export function compareTimestamps(a: string, b: string): number {
  const ms = (iso: string) => {
    const parsed = Date.parse(iso);
    return Number.isNaN(parsed) ? 0 : parsed;
  };
  const micros = (iso: string) => {
    const fraction = /\.(\d+)/.exec(iso)?.[1] ?? "";
    return Number(fraction.padEnd(6, "0").slice(3, 6));
  };
  return ms(b) - ms(a) || micros(b) - micros(a);
}

/** `existing` then the rows of `next` it doesn't have yet, newest first; equal timestamps keep the order received. */
export function mergeAlarmPages(existing: JournalAlarm[], next: JournalAlarm[]): JournalAlarm[] {
  const seen = new Set(existing.map(alarmKey));
  const merged = [...existing];
  for (const alarm of next) {
    const key = alarmKey(alarm);
    if (seen.has(key)) continue;
    seen.add(key);
    merged.push(alarm);
  }
  return merged.sort((a, b) => compareTimestamps(a.timestamp, b.timestamp));
}

/** A page shorter than the limit was the last one (a full page may come with extra tied rows, so `>=`). */
export function hasOlderAlarms(pageSize: number): boolean {
  return pageSize >= JOURNAL_LIMIT;
}
