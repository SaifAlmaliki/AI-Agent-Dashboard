import { SIGNED_OUT_MESSAGE } from "../api/messages.ts";
import { INCIDENT_HISTORY_HOURS, INCIDENT_RANGE_HOURS, JOURNAL_HOURS, rangeLabel } from "./ranges.ts";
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

/** "Stacker 07 incident, ": the screen-reader-only start of an incident link, so a link that shows just a time still says what it opens. */
export function incidentLinkPrefix(stacker: number): string {
  return `${stackerLabel(stacker)} incident, `;
}

/** "Stacker 07 stopped · 4 min", plus " · Manual" when an operator mode was involved. `duration` is already formatted. */
export function stopSummary(stacker: number, duration: string, manual: boolean): string {
  const base = `${stackerLabel(stacker)} stopped · ${duration}`;
  return manual ? `${base} · ${plantCopy.banner.manual}` : base;
}

/** "Dismissed by Ada at 19 Nov 12:30 UTC: test". `time` is already formatted; a missing name reads "someone". */
export function dismissedBy(name: string | null | undefined, time: string, reason: string | null | undefined): string {
  return `Dismissed by ${name || "someone"} at ${time}: ${reason ?? ""}`.trimEnd();
}

/** "12 / 500": the dismissal reason's length against its limit. */
export function reasonCounter(length: number, max: number): string {
  return `${length} / ${max}`;
}

/** One sentence for a 401 from the BFF, wherever a page's own request is refused. */
const SIGNED_OUT = SIGNED_OUT_MESSAGE;

export const plantCopy = {
  nav: {
    group: "Plant",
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
    recentEmpty: `No incidents in the last ${INCIDENT_HISTORY_HOURS / 24} days.`,
    statuses: { open: "Open", resolved: "Resolved", dismissed: "Dismissed" },
    downtime: "Downtime",
    started: "Started",
    title: "Incidents",
    statusFilterLabel: "Status",
    statusAll: "All",
    rangeFilterLabel: "Time range",
    ranges: INCIDENT_RANGE_HOURS.map((hours) => ({ hours, label: rangeLabel(hours) })),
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
    detail: {
      pageTitle: "Incident",
      back: "Incidents",
      started: "Started",
      ended: "Ended",
      stillRunning: "Still running",
      ongoing: "ongoing",
      none: "—",
      station: "Station",
      notFoundTitle: "Incident not found",
      timelineTitle: "Timeline",
      timelineHint: "Source time in UTC, one row per station. Hover a shape for its details.",
      showIgnored: "Show ignored alarms",
      showInfo: "Show info messages",
      togglesLabel: "Timeline filters",
      legend: {
        label: "Legend",
        alarm: "Alarm",
        warning: "Warning",
        info: "Info",
        ignored: "Ignored alarm",
        reset: "Reset",
        mode: "Mode change",
        anomaly: "Anomaly",
        stop: "Stop",
        packml: "PackML state",
        flapping: "PackML flapping",
      },
      kinds: { packml: "PackML", mode: "Mode", alarm: "Alarm", anomaly: "Anomaly", stop: "Stop" },
      alarmReset: "reset",
      flapping: (count: string, statuses: string) => `PackML flapping: ${count} changes (${statuses})`,
      ignoredSuffix: "ignored",
      itemsSummary: "All timeline items",
      itemsEmpty: "Nothing recorded in this window.",
      truncated: "This period has more alarms or anomalies than could be loaded, so the latest ones are missing below.",
      stopsTitle: "Stops",
      stopsEmpty: "No stops.",
      stopColumns: {
        started: "Started",
        ended: "Ended",
        duration: "Duration",
        firstAlarm: "First alarm",
        alarms: "Alarms",
        notes: "Notes",
      },
      stopNotes: { manual: "Manual", dataGap: "Data gap", short: "Short" },
      anomaliesTitle: "Anomalies",
      anomaliesEmpty: "No anomalies in this window.",
      anomalyDirection: { high: "high", low: "low" },
      openInTrends: "Open in trends",
      scoreLabel: "score",
      peakLabel: "peak",
    },
    dismiss: {
      button: "Dismiss",
      title: "Dismiss this incident?",
      description: "Dismissing marks it as not worth following up, for everyone. It can't be undone.",
      reasonLabel: "Reason",
      reasonPlaceholder: "Why doesn't this need follow-up?",
      submit: "Dismiss incident",
      submitting: "Dismissing…",
      cancel: "Cancel",
      close: "Close",
      conflict: "Someone already dismissed this incident.",
      signedOut: SIGNED_OUT,
      failed: "Couldn't dismiss the incident. Try again.",
      tooLong: "Use at most 500 characters.",
    },
  },
  journal: {
    title: "Alarm journal",
    filtersLabel: "Filter alarms",
    scopeLabel: "Stacker",
    scopeAll: "All stackers",
    stationLabel: "Station",
    stationAll: "All stations",
    station: (code: string) => `Station ${code}`,
    typeLabel: "Type",
    typeAll: "All types",
    types: { alarm: "Alarm", warning: "Warning", info: "Info" },
    rangeLabel: "Time range",
    ranges: JOURNAL_HOURS.map((hours) => ({ hours, label: `Last ${rangeLabel(hours)}` })),
    searchLabel: "Text contains",
    searchPlaceholder: "Search alarm text",
    showIgnored: "Show ignored",
    apply: "Apply",
    reset: "Reset",
    tableLabel: "Alarm journal, newest first",
    columns: { time: "Time (UTC)", stacker: "Stacker", station: "Station", number: "No.", type: "Type", state: "State", text: "Text" },
    states: { active: "Active", reset: "Reset" },
    ignored: "Ignored",
    ignoredTitle: (reason: string | null) => (reason ? `Ignored: ${reason}` : "Ignored"),
    empty: "No alarms match these filters.",
    loadOlder: "Load older",
    loadingOlder: "Loading…",
    loadError: "Couldn't load older alarms.",
    signedOut: SIGNED_OUT,
    retry: "Try again",
    shown: (count: number) => `${count} ${count === 1 ? "alarm" : "alarms"} shown`,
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
    fixedWindow: "Fixed window {start} – {end}",
    chartSummaryFixed: "Line chart of {count} tags in the fixed window {start} to {end}.",
    backToLive: "Back to live",
    anomalyLegend: "Anomaly period",
    anomaliesError: "Anomalies couldn't be loaded, so the chart shows no anomaly bands.",
    anomaliesTruncated: "The anomaly list is full, so older anomalies in this period may be missing.",
    anomalySummary: "Anomaly on {series} {start}–{end} UTC",
    anomalySummaryMore: "{count} more not listed",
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
