// Client-safe: the browser's one way to read JSON through the BFF (`/api/rca/*`).
export type BffResult<T> = { ok: true; data: T } | { ok: false; status: number };

/**
 * GET `path` (a BFF path with its query), never cached. Failures come back as a status instead of an exception, so every
 * caller decides what a failure means (keep the old data, show a note, say "signed out" on 401): the HTTP status of a
 * refused request, 502 for an answer that isn't JSON, 0 when the request couldn't be made or was aborted through `signal`
 * (callers that abort check `signal.aborted` before using the result).
 */
export async function getBffJson<T>(path: string, signal?: AbortSignal): Promise<BffResult<T>> {
  try {
    const response = await fetch(path, { cache: "no-store", signal });
    if (!response.ok) return { ok: false, status: response.status };
    try {
      return { ok: true, data: (await response.json()) as T };
    } catch {
      return { ok: false, status: 502 };
    }
  } catch {
    return { ok: false, status: 0 };
  }
}
