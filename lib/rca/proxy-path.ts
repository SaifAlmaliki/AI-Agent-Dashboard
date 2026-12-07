const ALLOWED_FIRST_SEGMENTS = new Set(["meta", "assets", "tags", "series", "alarms"]);

/**
 * Validates the catch-all path of the BFF proxy and joins it for rca-api. Returns null for anything that isn't on the
 * allowlist or could be used to climb out of `/v1/`: empty parts, `..`, encoded dots or slashes, backslashes.
 */
export function parseProxyPath(segments: string[]): string | null {
  if (segments.length === 0 || !ALLOWED_FIRST_SEGMENTS.has(segments[0])) return null;
  for (const segment of segments) {
    if (segment === "" || segment.includes("..") || segment.includes("\\")) return null;
    if (/%(2e|2f|5c)/i.test(segment)) return null;
  }
  return segments.join("/");
}
