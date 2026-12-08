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

/**
 * The body as text, or null as soon as it is longer than `maxBytes`: a chunked body has no Content-Length to trust, so
 * the stream is read chunk by chunk and cancelled at the cap instead of being buffered whole.
 */
export async function readCapped(body: ReadableStream<Uint8Array> | null, maxBytes: number): Promise<string | null> {
  if (body === null) return "";
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let total = 0;
  let text = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return text + decoder.decode();
    total += value.byteLength;
    if (total > maxBytes) {
      await reader.cancel().catch(() => undefined);
      return null;
    }
    text += decoder.decode(value, { stream: true });
  }
}

/** This site's origins as the request sees them: its own URL, and the public one a proxy forwards (`X-Forwarded-Host`). */
function ownOrigins(request: Request): string[] {
  const url = new URL(request.url);
  const origins = [url.origin];
  const host = request.headers.get("x-forwarded-host")?.split(",")[0].trim();
  if (host) {
    const proto = request.headers.get("x-forwarded-proto")?.split(",")[0].trim() || url.protocol.slice(0, -1);
    origins.push(`${proto}://${host}`);
  }
  return origins;
}

export type DismissRequest =
  | { ok: true; path: string; json: unknown }
  | { ok: false; status: 400 | 403 | 404 | 413 | 415; error: string };

const TOO_LARGE = "The request is too large.";

/**
 * Everything the BFF checks about a dismissal before it contacts rca-service, in this order: the path (404), a browser's
 * `Origin` that isn't this site's (403; requests without one, like curl, pass: the session cookie is the credential and it
 * is SameSite), the declared length (413), then the body read with a byte cap (413), its type (415) and its shape (400).
 */
export async function prepareDismiss(request: Request, segments: string[]): Promise<DismissRequest> {
  const path = parseDismissPath(segments);
  if (!path) return { ok: false, status: 404, error: "Not found." };

  const origin = request.headers.get("origin");
  if (origin !== null && !ownOrigins(request).includes(origin)) {
    return { ok: false, status: 403, error: "Cross-site requests aren't allowed." };
  }

  if (Number(request.headers.get("content-length")) > DISMISS_BODY_MAX_BYTES) return { ok: false, status: 413, error: TOO_LARGE };
  const text = await readCapped(request.body, DISMISS_BODY_MAX_BYTES);
  if (text === null) return { ok: false, status: 413, error: TOO_LARGE };

  const checked = checkDismissBody(request.headers.get("content-type"), text);
  if (!checked.ok) {
    const error = { 400: "Send a JSON object.", 413: TOO_LARGE, 415: "Send JSON." }[checked.status];
    return { ok: false, status: checked.status, error };
  }
  return { ok: true, path, json: checked.json };
}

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
