// Client-safe leaf: the time ranges the plant pages offer. No imports, so `copy.ts` can build its labels from them.

/** How far back the incident pages can look: 30 days, the twin's retention (`RETENTION_DAYS`), and the API's `hours` maximum. */
export const INCIDENT_HISTORY_HOURS = 720;

/** The time ranges the incident list offers, in hours (24 h, 7 d, 30 d). */
export const INCIDENT_RANGE_HOURS = [24, 168, INCIDENT_HISTORY_HOURS] as const;

/** The time ranges the alarm journal offers, in hours (24 h, 7 d). */
export const JOURNAL_HOURS = [24, 168] as const;

/** "6 h", "24 h", "7 d", "30 d": hours below two days, whole days from there. */
export function rangeLabel(hours: number): string {
  return hours < 48 ? `${hours} h` : `${Math.round(hours / 24)} d`;
}
