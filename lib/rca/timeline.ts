import { plantCopy } from "./copy.ts";
import type { TimelineItem } from "./incidents.ts";
import { STATUS_META, utcClock, type StackerStatus } from "./status.ts";

// Client-safe and pure: the geometry of the incident timeline. `components/plant/incident-timeline.tsx` only draws it.

const hhmm = (ms: number) => utcClock(ms);

/** The plant's stations top to bottom. `M` is the machine itself: PackML, stops. Unknown stations are drawn after these. */
export const STATION_ORDER = ["M", "A", "K", "C", "D", "E", "G"] as const;
const MACHINE_ROW = STATION_ORDER[0];

// Fallback only: the API sends each PackML item's status (option A, with the mode in effect). These are the
// state groups of config/stacker.yaml, for an answer from an older API that has no `status`.
const RUNNING_STATES: readonly number[] = [6];
const STOPPED_STATES: readonly number[] = [2, 7, 8, 9, 10, 11];

/** Running 6, stopped 2/7-11, every other state is suspended; no state at all is unconfirmed. Ignores the mode: prefer `item.status`. */
export function packmlStatus(code: number | null | undefined): StackerStatus {
  if (code === null || code === undefined) return "unconfirmed";
  if (RUNNING_STATES.includes(code)) return "running";
  return STOPPED_STATES.includes(code) ? "stopped" : "suspended";
}

/** The API's status for a PackML item; `null` (unknown state) is unconfirmed; a missing field falls back to the state's group. */
function itemStatus(item: TimelineItem): StackerStatus {
  if (item.status === undefined) return packmlStatus(item.code);
  return item.status ?? "unconfirmed";
}

/**
 * The PackML state over a stretch of time, as fractions of the window (0..1). `count` is how many PackML changes it
 * stands for. A "flapping" band is a run of changes each too short to see; `statuses` lists the statuses in it.
 */
export type Band = {
  x0: number;
  x1: number;
  status: StackerStatus | "flapping";
  code: number | null;
  count: number;
  statuses: StackerStatus[];
  startMs: number;
  endMs: number;
  item: TimelineItem;
};
/** A single moment: an alarm activation or reset, or a mode change. */
export type Mark = { x: number; kind: "alarm" | "mode"; ignored: boolean; item: TimelineItem };
/** An anomaly or a stop over a stretch of time; `open` when it has no end yet (it then runs to the source "now"). */
export type Span = { x0: number; x1: number; kind: "anomaly" | "stop"; open: boolean; item: TimelineItem };
export type TimelineRow = { station: string; packml: Band[]; marks: Mark[]; spans: Span[] };
export type Tick = { x: number; label: string; at: number };
/** One line of the accessible list. */
export type ListEntry = { key: string; text: string };

const MINUTE_MS = 60_000;
/** The API ends a timeline window 2 min after the incident's end (or the source "now"). */
const WINDOW_TAIL_MS = 2 * MINUTE_MS;
/** Bands narrower than this fraction of the window can't be told apart; a run of them becomes one flapping band. */
export const FLAP_MIN_WIDTH = 0.001;
const MAX_TICKS = 12;
const TICK_STEPS_MIN = [10, 30, 60, 120] as const;

/**
 * Minutes between ticks: 2 up to a 30-minute window, 5 up to an hour; beyond that the smallest of 10, 30, 60 and 120
 * that gives at most 12 ticks (the largest if none does).
 */
export function tickStepMinutes(windowMs: number): number {
  if (windowMs <= 30 * MINUTE_MS) return 2;
  if (windowMs <= 60 * MINUTE_MS) return 5;
  const fits = TICK_STEPS_MIN.find((step) => Math.floor(windowMs / (step * MINUTE_MS)) + 1 <= MAX_TICKS);
  return fits ?? TICK_STEPS_MIN[TICK_STEPS_MIN.length - 1];
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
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
    ticks.push({ x: (at - startMs) / (endMs - startMs), label: hhmm(at), at });
  }
  return ticks;
}

/** Neighbouring bands with the same status become one (the state code stays only when they share it). */
function mergeSameStatus(bands: Band[]): Band[] {
  const merged: Band[] = [];
  for (const band of bands) {
    const last = merged[merged.length - 1];
    if (last !== undefined && last.status === band.status) {
      last.x1 = band.x1;
      last.endMs = band.endMs;
      last.count += band.count;
      if (last.code !== band.code) last.code = null;
    } else {
      merged.push({ ...band, statuses: [...band.statuses] });
    }
  }
  return merged;
}

/** Runs of two or more bands narrower than `FLAP_MIN_WIDTH` become one flapping band over the whole run. */
function coalesceFlapping(bands: Band[]): Band[] {
  const out: Band[] = [];
  let run: Band[] = [];
  const flush = () => {
    if (run.length === 1) out.push(run[0]);
    else if (run.length > 1) {
      const statuses: StackerStatus[] = [];
      for (const band of run) if (band.status !== "flapping" && !statuses.includes(band.status)) statuses.push(band.status);
      out.push({
        x0: run[0].x0,
        x1: run[run.length - 1].x1,
        status: "flapping",
        code: null,
        count: run.reduce((sum, band) => sum + band.count, 0),
        statuses,
        startMs: run[0].startMs,
        endMs: run[run.length - 1].endMs,
        item: run[0].item,
      });
    }
    run = [];
  };
  for (const band of bands) {
    if (band.x1 - band.x0 < FLAP_MIN_WIDTH) run.push(band);
    else {
      flush();
      out.push(band);
    }
  }
  flush();
  return out;
}

/**
 * Turns the API's timeline items into rows for one time axis from `windowStart` to `windowEnd`. Every x is a fraction of
 * the window, clamped to 0..1, so an item outside the window sits on the edge. Row `M` always exists and is the only one
 * with PackML bands; other rows exist only when something sits on them, in `STATION_ORDER`, unknown stations last
 * (by name). Items with an unreadable time are dropped (also from `list`).
 *
 * PackML bands are coloured by the API's `status`. Neighbouring bands with one status are merged, then runs of bands
 * too narrow to see (< 1/1000 of the window) become one "flapping" band, so a machine that flips its state twice a
 * second draws as one hatched stretch. A span with no end (`until` null or missing) runs to the source "now" (the window
 * end less the API's 2-minute tail), a PackML band to the window end. Ticks are at clock-aligned UTC minutes.
 *
 * `list` is every item in time order for the accessible list, with each flapping run as one entry; alarms, stops and the
 * rest stay one entry each.
 */
export function layoutTimeline(
  items: readonly TimelineItem[],
  windowStart: string,
  windowEnd: string,
): { rows: TimelineRow[]; ticks: Tick[]; list: ListEntry[] } {
  const startMs = Date.parse(windowStart);
  const endMs = Date.parse(windowEnd);
  const length = endMs - startMs;
  const x = (ms: number) => (length > 0 ? clamp01((ms - startMs) / length) : 0);
  const nowMs = endMs - WINDOW_TAIL_MS >= startMs ? endMs - WINDOW_TAIL_MS : endMs;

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

  const bands: Band[] = [];
  const entries: { at: number; item: TimelineItem; band?: Band }[] = [];
  for (const { item, at } of ordered) {
    const until = item.until === null || item.until === undefined ? NaN : Date.parse(item.until);
    const x0 = x(at);
    switch (item.kind) {
      case "packml": {
        const status = itemStatus(item);
        bands.push({
          x0,
          x1: Number.isNaN(until) ? 1 : x(until),
          status,
          code: item.code ?? null,
          count: 1,
          statuses: [status],
          startMs: at,
          endMs: Number.isNaN(until) ? endMs : until,
          item,
        });
        break;
      }
      case "alarm":
      case "mode":
        rowFor(item.station).marks.push({ x: x0, kind: item.kind, ignored: item.ignored, item });
        break;
      case "anomaly":
      case "stop":
        rowFor(item.station).spans.push({
          x0,
          x1: Number.isNaN(until) ? Math.max(x0, x(nowMs)) : x(until),
          kind: item.kind,
          open: Number.isNaN(until),
          item,
        });
        break;
    }
    if (item.kind !== "packml") entries.push({ at, item });
  }

  const machine = rowFor(MACHINE_ROW);
  machine.packml = coalesceFlapping(mergeSameStatus(bands));

  // The accessible list: every PackML change is an entry, except those inside a flapping run, which share one.
  const flapping = machine.packml.filter((band) => band.status === "flapping");
  const inRun = (at: number) => flapping.find((band) => at >= band.startMs && at < band.endMs);
  const flapShown = new Set<Band>();
  for (const { item, at } of ordered) {
    if (item.kind !== "packml") continue;
    const run = inRun(at);
    if (run === undefined) entries.push({ at, item });
    else if (!flapShown.has(run)) {
      flapShown.add(run);
      entries.push({ at: run.startMs, item, band: run });
    }
  }
  entries.sort((a, b) => a.at - b.at);
  const list = entries.map(({ item, at, band }, index) => ({
    key: `${at}-${item.kind}-${index}`,
    text: band === undefined ? describeItem(item) : describeFlapping(band),
  }));

  const sorted = [...rows.values()].sort(
    (a, b) => stationRank(a.station) - stationRank(b.station) || (stationRank(a.station) === STATION_ORDER.length ? a.station.localeCompare(b.station) : 0),
  );
  return { rows: sorted, ticks: layoutTicks(startMs, endMs), list };
}

/** "12:03:30" in UTC, or "—" when the time can't be read. */
export function clockTime(iso: string): string {
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "—";
  return utcClock(ms, true);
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
  const label = item.kind === "packml" ? `${item.label} (${STATUS_META[itemStatus(item)].label})` : item.label;
  const notes = [item.alarm_state === "reset" ? copy.alarmReset : null, item.ignored ? copy.ignoredSuffix : null].filter(Boolean);
  const suffix = notes.length > 0 ? ` (${notes.join(", ")})` : "";
  // The API already starts a stop's label with "Stop".
  const what = item.kind === "stop" ? label : `${kind}: ${label}`;
  return `${when} · ${copy.station} ${item.station} · ${what}${suffix}`;
}

/** "1 830": a count with a space between the thousands. */
function spaced(n: number): string {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

/**
 * "12:03–12:41 · PackML flapping: 1 830 changes (stopped/suspended)": the tooltip and list entry of a flapping band.
 * A run under a minute shows seconds ("12:03:10–12:03:50"), or both ends would read the same minute.
 */
export function describeFlapping(band: Band): string {
  const statuses = band.statuses.map((status) => STATUS_META[status].label.toLowerCase()).join("/");
  const seconds = band.endMs - band.startMs < 60_000;
  const clock = (ms: number) => utcClock(ms, seconds);
  return `${clock(band.startMs)}–${clock(band.endMs)} · ${copy.flapping(spaced(band.count), statuses)}`;
}
