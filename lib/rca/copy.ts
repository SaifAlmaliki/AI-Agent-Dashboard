import { STATUS_META } from "./status.ts";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

/**
 * "Replay · 19 Nov 2026". The day is read in UTC, like every timestamp from the twin, so the label
 * matches the data whatever the viewer's timezone. Months are spelled out here because Intl's
 * en-GB output differs between Node and browser versions ("Sep" or "Sept").
 */
export function replayLabel(dateIso: string): string {
  const date = new Date(dateIso);
  if (Number.isNaN(date.getTime())) return "Replay";
  return `Replay · ${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

export const plantCopy = {
  overview: {
    title: "Stacking area",
    eyebrow: "Battery manufacturing / OP100",
    description: "Live status of all 32 stackers.",
    legendLabel: "Status",
    summaryLabel: "Stackers by status",
    statusCardTitle: "Stacker status",
    mapped: "mapped",
    gridLabel: "Stackers 1 to 32",
    alarmsPerStackerTitle: "Alarm reports per stacker",
    alarmsPerStackerHint: "Last 24 hours",
    alarmsTotal: "alarm reports",
    topAlarmsTitle: "Top five alarms over 24 hours",
    topAlarmsHint: "Stacker {stacker}, most frequent first",
    heatStripLabel: "Alarm count per hour, oldest first",
    noAlarms: "No alarms in this period.",
    notInPilotTooltip: "Not in pilot",
  },
  stacker: {
    eyebrow: "Stacking area",
    stationsTitle: "Stations",
    alarmsTitle: "Active alarms",
    noActiveAlarms: "No active alarms.",
    since: "Since",
    lastSeen: "Last seen",
    packmlState: "PackML state",
    packmlMode: "PackML mode",
    tagsTitle: "Process values",
    noTagValue: "No value yet",
    openTrends: "Open trends",
    backToOverview: "Stacking area",
  },
  trends: {
    title: "Trends",
    eyebrow: "Stacker 7",
    rangeLabel: "Time range",
    ranges: [
      { value: "15m", label: "15 min" },
      { value: "1h", label: "1 h" },
      { value: "6h", label: "6 h" },
    ],
    tagPickerLabel: "Tags",
    tagPickerPlaceholder: "Add a tag",
    tagLimit: 10,
    tagLimitMessage: "You can compare up to 10 tags.",
    emptySelection: "Choose a tag to see its trend.",
    noPoints: "No data in this period.",
  },
  badges: {
    readOnly: "Read-only — no PLC writes",
    live: "Live",
    replayFallback: "Replay",
  },
  stream: {
    connected: "Live updates on",
    reconnecting: "Reconnecting…",
    signedOut: "Sign in again to see live updates.",
    lagged: "Some updates were skipped. Showing the latest values.",
  },
  unavailable: {
    title: "Plant data is unavailable",
    message: "The twin service isn't reachable. Check that rca-api is running.",
    retry: "Try again",
  },
  status: {
    running: STATUS_META.running.label,
    stopped: STATUS_META.stopped.label,
    suspended: STATUS_META.suspended.label,
    unconfirmed: STATUS_META.unconfirmed.label,
  },
  replayLabel,
} as const;
