import type { components } from "@/lib/api/types";

export type StackerState = components["schemas"]["StackerState"];
export type StackerStatus = StackerState["status"];

/** Keys, not components, so this file loads without React. `components/plant/status-icon.tsx` maps them to lucide icons. */
export type StatusIconKey = "play" | "square" | "pause" | "circle-dashed";

export const STATUS_ORDER: readonly StackerStatus[] = ["running", "stopped", "suspended", "unconfirmed"];

/** One map for every status colour. `fillClass` is for SVG shapes (the incident timeline bands) and uses the same token as the tile. */
export const STATUS_META: Record<
  StackerStatus,
  { label: string; icon: StatusIconKey; tileClass: string; dotClass: string; fillClass: string }
> = {
  running: {
    label: "Running",
    icon: "play",
    tileClass: "bg-status-running text-status-running-foreground",
    dotClass: "bg-status-running ring-1 ring-foreground/20",
    fillClass: "fill-status-running",
  },
  stopped: {
    label: "Stopped",
    icon: "square",
    tileClass: "bg-status-stopped text-status-stopped-foreground",
    dotClass: "bg-status-stopped ring-1 ring-foreground/20",
    fillClass: "fill-status-stopped",
  },
  suspended: {
    label: "Suspended",
    icon: "pause",
    tileClass: "bg-status-suspended text-status-suspended-foreground",
    dotClass: "bg-status-suspended ring-1 ring-foreground/20",
    fillClass: "fill-status-suspended",
  },
  unconfirmed: {
    label: "No data",
    icon: "circle-dashed",
    tileClass: "bg-status-unknown text-status-unknown-foreground status-hatched",
    dotClass: "bg-status-unknown status-hatched ring-1 ring-foreground/20",
    fillClass: "fill-status-unknown",
  },
};

export function statusCounts(states: StackerState[]): Record<StackerStatus, number> {
  const counts: Record<StackerStatus, number> = { running: 0, stopped: 0, suspended: 0, unconfirmed: 0 };
  for (const state of states) counts[state.status] += 1;
  return counts;
}

/** How long ago a stacker was last heard from: "No data", "5 s", "4 min" or "2 h". */
export function formatFreshness(lastSeen: string | null, now: Date): string {
  if (lastSeen === null) return "No data";
  const seen = Date.parse(lastSeen);
  if (Number.isNaN(seen)) return "No data";
  const seconds = Math.max(0, Math.floor((now.getTime() - seen) / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h`;
}

const UTC_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

/** "14:03" (or "14:03:09" with `seconds`) in UTC, for a time in epoch milliseconds. The one place the plant UI pads a clock. */
export function utcClock(ms: number, seconds = false): string {
  const date = new Date(ms);
  const pad = (n: number) => String(n).padStart(2, "0");
  const hhmm = `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`;
  return seconds ? `${hhmm}:${pad(date.getUTCSeconds())}` : hhmm;
}

/** "19 Nov 14:03 UTC", or "19 Nov 14:03:09 UTC" with `{ seconds: true }`. Read in UTC like every twin timestamp, so server and browser render the same text. */
export function formatUtcTime(iso: string | null, options: { seconds?: boolean } = {}): string {
  if (iso === null) return "No data";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "No data";
  return `${date.getUTCDate()} ${UTC_MONTHS[date.getUTCMonth()]} ${utcClock(date.getTime(), options.seconds)} UTC`;
}
