import { plantCopy } from "./copy.ts";
import type { TimelineItem } from "./incidents.ts";
import { STATUS_META, type StackerStatus } from "./status.ts";

// Client-safe and pure: the geometry of the incident timeline. `components/plant/incident-timeline.tsx` only draws it.

/** The plant's stations top to bottom. `M` is the machine itself: PackML, stops. Unknown stations are drawn after these. */
export const STATION_ORDER = ["M", "A", "K", "C", "D", "E", "G"] as const;
const MACHINE_ROW = STATION_ORDER[0];

// The PackML state groups of config/stacker.yaml (option A: a stopped state is `stopped` in any mode).
const RUNNING_STATES: readonly number[] = [6];
const STOPPED_STATES: readonly number[] = [2, 7, 8, 9, 10, 11];

/** Running 6, stopped 2/7-11, every other state is suspended; no state at all is unconfirmed. */
export function packmlStatus(code: number | null | undefined): StackerStatus {
  if (code === null || code === undefined) return "unconfirmed";
  if (RUNNING_STATES.includes(code)) return "running";
  return STOPPED_STATES.includes(code) ? "stopped" : "suspended";
}

/** A PackML state over a stretch of time. `x0`/`x1` are fractions of the window, 0..1. */
export type Band = { x0: number; x1: number; status: StackerStatus; code: number | null; item: TimelineItem };
/** A single moment: an alarm activation or reset, or a mode change. */
export type Mark = { x: number; kind: "alarm" | "mode"; ignored: boolean; item: TimelineItem };
/** An anomaly or a stop over a stretch of time; `open` when it has no end yet (it then runs to the window end). */
export type Span = { x0: number; x1: number; kind: "anomaly" | "stop"; open: boolean; item: TimelineItem };
export type TimelineRow = { station: string; packml: Band[]; marks: Mark[]; spans: Span[] };
export type Tick = { x: number; label: string };

const MINUTE_MS = 60_000;

/** Minutes between ticks: 2 up to a 30-minute window, 5 up to an hour, 10 beyond. */
export function tickStepMinutes(windowMs: number): 2 | 5 | 10 {
  if (windowMs <= 30 * MINUTE_MS) return 2;
  return windowMs <= 60 * MINUTE_MS ? 5 : 10;
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function hhmm(ms: number): string {
  const date = new Date(ms);
  return `${String(date.getUTCHours()).padStart(2, "0")}:${String(date.getUTCMinutes()).padStart(2, "0")}`;
}

function stationRank(station: string): number {
  const rank = STATION_ORDER.indexOf(station as (typeof STATION_ORDER)[number]);
  return rank === -1 ? STATION_ORDER.length : rank;
}

function layoutTicks(startMs: number, endMs: number): Tick[] {
  if (!(endMs > startMs)) return [];
  const stepMs = tickStepMinutes(endMs - startMs) * MINUTE_MS;
  const ticks: Tick[] = [];
  for (let at = Math.ceil(startMs / stepMs) * stepMs; at <= endMs; at += stepMs) {
    ticks.push({ x: (at - startMs) / (endMs - startMs), label: hhmm(at) });
  }
  return ticks;
}

/**
 * Turns the API's timeline items into rows for one time axis from `windowStart` to `windowEnd`. Every x is a fraction of
 * the window, clamped to 0..1, so an item outside the window sits on the edge. Row `M` always exists and is the only one
 * with PackML bands; other rows exist only when something sits on them, in `STATION_ORDER`, unknown stations last
 * (by name). Items with an unreadable time are dropped. A span with no end (`until` null or missing) runs to the window end.
 * Ticks are at clock-aligned UTC minutes.
 */
export function layoutTimeline(
  items: readonly TimelineItem[],
  windowStart: string,
  windowEnd: string,
): { rows: TimelineRow[]; ticks: Tick[] } {
  const startMs = Date.parse(windowStart);
  const endMs = Date.parse(windowEnd);
  const length = endMs - startMs;
  const x = (ms: number) => (length > 0 ? clamp01((ms - startMs) / length) : 0);

  const rows = new Map<string, TimelineRow>([[MACHINE_ROW, { station: MACHINE_ROW, packml: [], marks: [], spans: [] }]]);
  const rowFor = (station: string) => {
    let row = rows.get(station);
    if (!row) rows.set(station, (row = { station, packml: [], marks: [], spans: [] }));
    return row;
  };

  const ordered = items
    .map((item) => ({ item, at: Date.parse(item.at) }))
    .filter(({ at }) => !Number.isNaN(at))
    .sort((a, b) => a.at - b.at);

  for (const { item, at } of ordered) {
    const until = item.until === null || item.until === undefined ? NaN : Date.parse(item.until);
    const x0 = x(at);
    const x1 = Number.isNaN(until) ? 1 : x(until);
    switch (item.kind) {
      case "packml":
        rowFor(MACHINE_ROW).packml.push({ x0, x1, status: packmlStatus(item.code), code: item.code ?? null, item });
        break;
      case "alarm":
      case "mode":
        rowFor(item.station).marks.push({ x: x0, kind: item.kind, ignored: item.ignored, item });
        break;
      case "anomaly":
      case "stop":
        rowFor(item.station).spans.push({ x0, x1, kind: item.kind, open: Number.isNaN(until), item });
        break;
    }
  }

  const sorted = [...rows.values()].sort(
    (a, b) => stationRank(a.station) - stationRank(b.station) || (stationRank(a.station) === STATION_ORDER.length ? a.station.localeCompare(b.station) : 0),
  );
  return { rows: sorted, ticks: layoutTicks(startMs, endMs) };
}

/** "12:03:30" in UTC, or "—" when the time can't be read. */
export function clockTime(iso: string): string {
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "—";
  return `${hhmm(ms)}:${String(new Date(ms).getUTCSeconds()).padStart(2, "0")}`;
}

const copy = plantCopy.incidents.detail;

/**
 * One line that says what a timeline item is, for its tooltip and for the accessible list:
 * "12:03:30 · Station E · Alarm: Separator unwinding correction (ignored)". Items with an end show "12:00:00–12:07:00",
 * or "12:07:00–ongoing" while they have none.
 */
export function describeItem(item: TimelineItem): string {
  const spans = item.kind === "packml" || item.kind === "stop" || item.kind === "anomaly";
  const until = item.until ?? null;
  const when = spans ? `${clockTime(item.at)}–${until === null ? copy.ongoing : clockTime(until)}` : clockTime(item.at);
  const kind = item.kind === "alarm" ? copy.legend[item.alert_type ?? "alarm"] : copy.kinds[item.kind];
  const label = item.kind === "packml" ? `${item.label} (${STATUS_META[packmlStatus(item.code)].label})` : item.label;
  const notes = [item.alarm_state === "reset" ? copy.alarmReset : null, item.ignored ? copy.ignoredSuffix : null].filter(Boolean);
  const suffix = notes.length > 0 ? ` (${notes.join(", ")})` : "";
  // The API already starts a stop's label with "Stop".
  const what = item.kind === "stop" ? label : `${kind}: ${label}`;
  return `${when} · ${copy.station} ${item.station} · ${what}${suffix}`;
}