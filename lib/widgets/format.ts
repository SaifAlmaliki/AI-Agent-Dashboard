export function taskDuration(start: Date, end: Date): string {
  const seconds = Math.max(0, Math.round((end.getTime() - start.getTime()) / 1000));
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s`;
}

/** IANA names only. Intl also takes UTC offsets ("+02:00", "+0200", "+02", "-05:30"), which the server's zone data can't read. */
export function isValidTimeZone(timezone: string): boolean {
  if (/^[+\-\u2212]/.test(timezone)) return false;
  try {
    new Intl.DateTimeFormat("en", { timeZone: timezone });
    return true;
  } catch {
    return false;
  }
}
