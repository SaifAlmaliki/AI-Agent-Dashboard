import { INCIDENT_RANGE_HOURS } from "./incidents.ts";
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

/** "07": a stacker number as the plant writes it. */
export function stackerNumber(n: number): string {
  return String(n).padStart(2, "0");
}

/** "Stacker 07". */
export function stackerLabel(n: number): string {
  return `Stacker ${stackerNumber(n)}`;
}

const RANGE_LABELS: Record<(typeof INCIDENT_RANGE_HOURS)[number], string> = { 24: "24 h", 168: "7 d", 720: "30 d" };

/** "Stacker 07 incident, ": the screen-reader-only start of an incident link, so a link that shows just a time still says what it opens. */
export function incidentLinkPrefix(stacker: number): string {
  return `${stackerLabel(stacker)} incident, `;
}

/** "Stacker 07 stopped · 4 min", plus " · Manual" when an operator mode was involved. `duration` is already formatted. */
export function stopSummary(stacker: number, duration: string, manual: boolean): string {
  const base = `${stackerLabel(stacker)} stopped · ${duration}`;
  return manual ? `${base} · ${plantCopy.banner.manual}` : base;
}

export const plantCopy = {
  nav: {
    overview: "Overview",
    incidents: "Incidents",
    alarmJournal: "Alarm journal",
    liveTrends: "Live trends",
  },
  banner: {
    title: "PRIORITY STOP",
    manual: "Manual",
    investigate: "Investigate →",
  },
  detection: {
    paused: "Detection paused — stops and incidents aren't being recorded. Check that rca-detect is running.",
  },
  incidents: {
    loadError: "Couldn't load incidents.",
    recentTitle: "Recent incidents",
    recentEmpty: "No incidents in the last 30 days.",
    downtime: "Downtime",
    started: "Started",
    title: "Incidents",
    statusFilterLabel: "Status",
    statusAll: "All",
    rangeFilterLabel: "Time range",
    ranges: INCIDENT_RANGE_HOURS.map((hours) => ({ hours, label: RANGE_LABELS[hours] })),
    tableLabel: "Incidents",
    columns: {
      status: "Status",
      stacker: "Stacker",
      stops: "Stops",
      firstAlarm: "First alarm",
      mode: "Mode",
    },
    noMode: "—",
    replay: "Replay",
    empty: "No incidents in this period.",
  },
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
    noTags: "No tags have reported under this asset yet.",
    noTagMatch: "No tags match your search.",
    tagSearchLabel: "Search tags",
    tagsSelected: "{count} of {max} selected",
    stationGroup: "Station {code}",
    chartLabel: "Trend chart",
    chartSummary: "Line chart of {count} tags over the last {range}, source time in UTC.",
    legendLabel: "Series shown",
    zoomHint: "Drag the handles under the chart to zoom in.",
    zoomPaused: "Zoomed in: live updates are paused.",
    resetZoom: "Reset zoom",
    loading: "Loading trend data…",
    loadError: "Couldn't load the trend data.",
    retry: "Try again",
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
    staleNote: "The live connection has been down too long to trust the last values. Tiles show No data until it returns.",
    staleNoteStacker: "The live connection has been down too long to trust the last values. The state shows No data until it returns.",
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
