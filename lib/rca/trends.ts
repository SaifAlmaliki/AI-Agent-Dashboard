import { plantCopy } from "./copy.ts";
import type { Anomaly } from "./incidents.ts";
import { utcClock } from "./status.ts";

/** `[epoch_ms, value]`, the shape rca-api's `/v1/series` uses once its nulls are dropped. */
export type Points = [number, number][];

export const TRENDS_PATH = "/dashboard/plant/trends";

export type TrendRange = "15m" | "1h" | "6h";

export const DEFAULT_RANGE: TrendRange = "1h";
export const RANGE_MS: Record<TrendRange, number> = { "15m": 900_000, "1h": 3_600_000, "6h": 21_600_000 };
export const MAX_TAGS = plantCopy.trends.tagLimit;
export const MAX_POINTS_PER_SERIES = 5000;
/** rca-api buckets a series at 10 s (it only goes higher past 5 000 buckets, which 6 h doesn't reach). Live points are bucketed the same way so rows line up. */
export const LIVE_BUCKET_MS = 10_000;

export const DEFAULT_TAG_SUFFIX = "_separator_tension";

export function parseRange(value: string | undefined): TrendRange {
  return value === "15m" || value === "1h" || value === "6h" ? value : DEFAULT_RANGE;
}

/** A series is one tag at one asset path; the same tag name can exist at several stations. */
export function selectionKey(assetPath: string, tag: string): string {
  return `${assetPath}|${tag}`;
}

export function splitKey(key: string): { asset: string; tag: string } | null {
  const at = key.indexOf("|");
  if (at <= 0 || at === key.length - 1) return null;
  return { asset: key.slice(0, at), tag: key.slice(at + 1) };
}

/**
 * Reads the `tags` URL parameter. `undefined` (no parameter) gives null so the caller can apply its default;
 * an empty value is a real, empty selection. Repeats and malformed keys are dropped and the list is cut to `max`.
 * Tag names with a comma can't be told apart from two keys.
 */
export function parseSelection(raw: string | undefined, max: number = MAX_TAGS): string[] | null {
  if (raw === undefined) return null;
  const keys: string[] = [];
  for (const part of raw.split(",")) {
    const key = part.trim();
    if (key === "" || splitKey(key) === null || keys.includes(key)) continue;
    keys.push(key);
    if (keys.length >= max) break;
  }
  return keys;
}

/** The trends page's query string. `from`/`to` (ISO times) open a fixed window and replace `range`, which is left out when not given. */
export function trendsQuery({
  asset,
  keys,
  range,
  from,
  to,
}: {
  asset: string;
  keys: string[];
  range?: TrendRange;
  from?: string;
  to?: string;
}): string {
  const params = new URLSearchParams();
  params.set("asset", asset);
  params.set("tags", keys.join(","));
  if (range !== undefined) params.set("range", range);
  if (from !== undefined) params.set("from", from);
  if (to !== undefined) params.set("to", to);
  return params.toString();
}

/** One entry per asset path, so rca-api (which answers for one exact path) is called once per path. */
export function groupByAsset(keys: string[]): { asset: string; tags: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const key of keys) {
    const parts = splitKey(key);
    if (!parts) continue;
    const tags = groups.get(parts.asset);
    if (tags) tags.push(parts.tag);
    else groups.set(parts.asset, [parts.tag]);
  }
  return [...groups].map(([asset, tags]) => ({ asset, tags }));
}

export function defaultSelection(tags: { asset_path: string; tag: string }[], max: number = MAX_TAGS): string[] {
  return tags
    .filter((info) => info.tag.endsWith(DEFAULT_TAG_SUFFIX))
    .map((info) => selectionKey(info.asset_path, info.tag))
    .sort()
    .slice(0, max);
}

export function stationCode(assetPath: string): string {
  return assetPath.split("/").filter(Boolean).pop() ?? assetPath;
}

/** "E · e_stacking_separator_tension" */
export function seriesLabel(key: string): string {
  const parts = splitKey(key);
  return parts ? `${stationCode(parts.asset)} · ${parts.tag}` : key;
}

export function stackerPath(stacker: number): string {
  return `de.sz/cp/stacking/${stacker}`;
}

const STACKER_PATH = /^de\.sz\/cp\/stacking\/(\d{1,3})((?:\/[A-Za-z0-9_-]+)*)$/;

/** The stacker number of a stacker's path or anything under it; null for any other path. */
export function stackerOf(asset: string): number | null {
  const match = STACKER_PATH.exec(asset.replace(/^\/+|\/+$/g, ""));
  return match === null ? null : Number(match[1]);
}

/** True for a pilot stacker's path or anything under it. */
export function inRcaScope(asset: string, rcaStackers: number[]): boolean {
  const stacker = stackerOf(asset);
  return stacker !== null && rcaStackers.includes(stacker);
}

type TagLike = { asset_path: string; tag: string; value: unknown; timestamp: string };

/** Numbers (and booleans as 0/1) of the selected keys from a stream `tags` message, one point per 10 s bucket, the last value winning. */
export function livePoints(items: TagLike[], selected: ReadonlySet<string>): Record<string, Points> {
  const buckets = new Map<string, Map<number, number>>();
  for (const item of items) {
    const key = selectionKey(item.asset_path, item.tag);
    if (!selected.has(key)) continue;
    const value = typeof item.value === "number" ? item.value : typeof item.value === "boolean" ? Number(item.value) : null;
    const time = Date.parse(item.timestamp);
    if (value === null || !Number.isFinite(value) || Number.isNaN(time)) continue;
    let series = buckets.get(key);
    if (!series) buckets.set(key, (series = new Map()));
    series.set(Math.floor(time / LIVE_BUCKET_MS) * LIVE_BUCKET_MS, value);
  }
  const out: Record<string, Points> = {};
  for (const [key, series] of buckets) out[key] = [...series].sort((a, b) => a[0] - b[0]);
  return out;
}

function mergePoints(existing: Points, incoming: Points): Points {
  if (incoming.length === 0) return existing;
  const byTime = new Map<number, number>(existing);
  for (const [time, value] of incoming) byTime.set(time, value);
  return [...byTime].sort((a, b) => a[0] - b[0]);
}

/**
 * Adds points to the store and trims it. The window ends at the latest point of any series and is `windowMs` long;
 * each series keeps at most `cap` of its newest points. Equal times take the incoming value. Never changes its input.
 */
export function applyLive(
  store: Record<string, Points>,
  incoming: Record<string, Points>,
  windowMs: number,
  cap: number = MAX_POINTS_PER_SERIES,
): Record<string, Points> {
  const keys = Object.keys(incoming);
  if (keys.length === 0) return store;
  const merged: Record<string, Points> = { ...store };
  for (const key of keys) merged[key] = mergePoints(store[key] ?? [], incoming[key]);

  let latest = -Infinity;
  for (const points of Object.values(merged)) {
    const last = points[points.length - 1];
    if (last && last[0] > latest) latest = last[0];
  }
  const start = latest - windowMs;
  const next: Record<string, Points> = {};
  for (const [key, points] of Object.entries(merged)) {
    let from = 0;
    while (from < points.length && points[from][0] < start) from += 1;
    from = Math.max(from, points.length - cap);
    next[key] = from === 0 ? points : points.slice(from);
  }
  return next;
}

export type ChartRow = { t: number } & Record<string, number>;

/** One row per distinct time with a value for each series that has a point there; `series` keys become the row's data keys. */
export function mergeRows(series: { key: string; points: Points }[]): ChartRow[] {
  const rows = new Map<number, ChartRow>();
  for (const { key, points } of series) {
    for (const [time, value] of points) {
      let row = rows.get(time);
      if (!row) rows.set(time, (row = { t: time }));
      row[key] = value;
    }
  }
  return [...rows.values()].sort((a, b) => a.t - b.t);
}

/** rca-api's answer for one asset path as store entries: keyed by selection key, null values dropped, ordered by time. */
export function normalizeSeries(asset: string, list: { tag: string; points: [number, number | null][] }[]): Record<string, Points> {
  const out: Record<string, Points> = {};
  for (const { tag, points } of list) {
    const clean: Points = [];
    for (const [time, value] of points) {
      if (value !== null && Number.isFinite(value) && Number.isFinite(time)) clean.push([time, value]);
    }
    out[selectionKey(asset, tag)] = clean.sort((a, b) => a[0] - b[0]);
  }
  return out;
}

export type TimeWindow = { start: string; end: string };

/** The query window for a range ending at the source clock `nowIso`. Null when the clock can't be read. */
export function windowBounds(nowIso: string, range: TrendRange): TimeWindow | null {
  const end = Date.parse(nowIso);
  if (Number.isNaN(end)) return null;
  return { start: new Date(end - RANGE_MS[range]).toISOString(), end: new Date(end).toISOString() };
}

export const MAX_FIXED_WINDOW_MS = 7 * 24 * 3_600_000;

/** A time with a zone (`Z` or `±hh:mm`), as the API sends it. Without a zone `Date.parse` would use the server's. */
const ISO_WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/;

/**
 * The `from`/`to` URL parameters of an incident's window as a fixed window, the strings unchanged (microseconds and all)
 * so the API gets what it sent. Null unless both are ISO times with a zone, `from` is before `to` and the span is at most 7 days.
 */
export function parseFixedWindow(from: string | undefined, to: string | undefined): TimeWindow | null {
  if (from === undefined || to === undefined || !ISO_WITH_ZONE.test(from) || !ISO_WITH_ZONE.test(to)) return null;
  const start = Date.parse(from);
  const end = Date.parse(to);
  if (Number.isNaN(start) || Number.isNaN(end) || end <= start || end - start > MAX_FIXED_WINDOW_MS) return null;
  return { start: from, end: to };
}

/** A span of one series to shade, in epoch ms. */
export type AnomalyBand = { start: number; end: number; key: string };

/**
 * The shaded spans for the selected series (`asset_path|tag`) inside `[startMs, endMs]`. An anomaly that has not ended
 * runs to `endMs`, the chart window's end on the source clock; every span is clamped to the window.
 */
export function anomalyBandsFor(anomalies: Anomaly[], keys: string[], startMs: number, endMs: number): AnomalyBand[] {
  const selected = new Set(keys);
  const bands: AnomalyBand[] = [];
  for (const item of anomalies) {
    const key = selectionKey(item.asset_path, item.tag);
    if (!selected.has(key)) continue;
    const from = Date.parse(item.started_at);
    const to = item.ended_at ? Date.parse(item.ended_at) : endMs;
    if (Number.isNaN(from) || Number.isNaN(to)) continue;
    const start = Math.max(from, startMs);
    const end = Math.min(to, endMs);
    if (end >= start) bands.push({ start, end, key });
  }
  return bands;
}

/** Adds `item`, or replaces the entry with the same id (an open anomaly that has since ended). Never changes its input. */
export function upsertAnomaly(list: Anomaly[], item: Anomaly): Anomaly[] {
  const at = list.findIndex((existing) => existing.id === item.id);
  if (at < 0) return [...list, item];
  const next = list.slice();
  next[at] = item;
  return next;
}

/**
 * `list` without the anomalies that ended before `startMs` (the chart window's start): live frames only ever add to the
 * list, so between two re-reads the window moves past old ones, and they would count towards the "list is full" note.
 * Open anomalies and ones with an unreadable end stay. Returns `list` itself when nothing goes.
 */
export function pruneAnomalies(list: Anomaly[], startMs: number): Anomaly[] {
  const kept = list.filter((item) => !item.ended_at || !(Date.parse(item.ended_at) < startMs));
  return kept.length === list.length ? list : kept;
}

/** The bands as text for screen readers, one entry per band (at most `max`, the rest counted). Empty when there are none. */
export function bandsSummary(bands: AnomalyBand[], max = 10): string {
  if (bands.length === 0) return "";
  const copy = plantCopy.trends;
  const parts = bands.slice(0, max).map((band) =>
    copy.anomalySummary
      .replace("{series}", seriesLabel(band.key))
      .replace("{start}", utcClock(band.start, true))
      .replace("{end}", utcClock(band.end, true)),
  );
  if (bands.length > max) parts.push(copy.anomalySummaryMore.replace("{count}", String(bands.length - max)));
  return `${parts.join(". ")}.`;
}

/** The API's largest page; a full one means older anomalies in the window may be missing. */
export const ANOMALY_LIMIT = 1000;

/** The `/v1/anomalies` parameters for the chart: the fixed window, or whole hours that cover the range (clamping trims the rest). */
export function anomalyParams({ stacker, range, fixed }: { stacker: number | null; range: TrendRange; fixed?: TimeWindow | null }) {
  return {
    ...(stacker === null ? {} : { stacker }),
    ...(fixed ? { start: fixed.start, end: fixed.end } : { hours: Math.ceil(RANGE_MS[range] / 3_600_000) }),
    limit: ANOMALY_LIMIT,
  };
}

/** The same parameters as a query string, for the browser's BFF call. */
export function anomalyQuery(params: ReturnType<typeof anomalyParams>): string {
  return new URLSearchParams(Object.entries(params).map(([name, value]) => [name, String(value)])).toString();
}

/** The chart window's end on the source clock: the end of the last fetch, or a newer live point. Never the wall clock. */
export function liveWindowEnd(store: Record<string, Points>, fetchedEnd: number): number {
  let end = fetchedEnd;
  for (const points of Object.values(store)) {
    const last = points[points.length - 1];
    if (last && last[0] > end) end = last[0];
  }
  return end;
}
