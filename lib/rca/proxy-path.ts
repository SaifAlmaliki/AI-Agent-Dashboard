import { isUuid } from "./incidents.ts";

const ALLOWED_FIRST_SEGMENTS = new Set(["meta", "assets", "tags", "series", "alarms", "stops", "incidents", "anomalies"]);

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

/** The one POST the BFF forwards: `incidents/<uuid>/dismiss`. Anything else is null (404, rca-service is never contacted). */
export function parseDismissPath(segments: string[]): string | null {
  const [first, id, last] = segments;
  if (segments.length !== 3 || first !== "incidents" || last !== "dismiss" || !isUuid(id)) return null;
  return segments.join("/");
}

export const DISMISS_BODY_MAX_BYTES = 2048;

export type DismissBodyCheck = { ok: true; json: unknown } | { ok: false; status: 400 | 413 | 415 };

/** 415 unless JSON, 413 when over 2 KB (UTF-8 bytes, not characters), 400 unless the body is a JSON object. */
export function checkDismissBody(contentType: string | null, body: string): DismissBodyCheck {
  const mediaType = (contentType ?? "").split(";")[0].trim().toLowerCase();
  if (mediaType !== "application/json") return { ok: false, status: 415 };
  if (new TextEncoder().encode(body).length > DISMISS_BODY_MAX_BYTES) return { ok: false, status: 413 };
  let json: unknown;
  try {
    json = JSON.parse(body);
  } catch {
    return { ok: false, status: 400 };
  }
  if (typeof json !== "object" || json === null || Array.isArray(json)) return { ok: false, status: 400 };
  return { ok: true, json };
}
