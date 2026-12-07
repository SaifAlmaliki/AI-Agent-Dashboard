import type { components } from "./api-types.ts";

export type StackerState = components["schemas"]["StackerState"];
export type StackerStatus = StackerState["status"];

/** Keys, not components, so this file loads without React. `components/plant/status-icon.tsx` maps them to lucide icons. */
export type StatusIconKey = "play" | "square" | "pause" | "circle-dashed";

export const STATUS_ORDER: readonly StackerStatus[] = ["running", "stopped", "suspended", "unconfirmed"];

export const STATUS_META: Record<
  StackerStatus,
  { label: string; icon: StatusIconKey; tileClass: string; dotClass: string }
> = {
  running: {
    label: "Running",
    icon: "play",
    tileClass: "bg-status-running text-status-running-foreground",
    dotClass: "bg-status-running ring-1 ring-foreground/20",
  },
  stopped: {
    label: "Stopped",
    icon: "square",
    tileClass: "bg-status-stopped text-status-stopped-foreground",
    dotClass: "bg-status-stopped ring-1 ring-foreground/20",
  },
  suspended: {
    label: "Suspended",
    icon: "pause",
    tileClass: "bg-status-suspended text-status-suspended-foreground",
    dotClass: "bg-status-suspended ring-1 ring-foreground/20",
  },
  unconfirmed: {
    label: "No data",
    icon: "circle-dashed",
    tileClass: "bg-status-unknown text-status-unknown-foreground status-hatched",
    dotClass: "bg-status-unknown status-hatched ring-1 ring-foreground/20",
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

/** "19 Nov 14:03 UTC". Read in UTC like every twin timestamp, so server and browser render the same text. */
export function formatUtcTime(iso: string | null): string {
  if (iso === null) return "No data";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "No data";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getUTCDate()} ${UTC_MONTHS[date.getUTCMonth()]} ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`;
}
