import type { SourceMode } from "./stream.ts";

export const REPLAY_META_POLL_MS = 5000;
export const LIVE_META_POLL_MS = 30_000;

/** How often the page re-reads `/api/rca/meta`: a replay's source clock moves fast, a live one is the wall clock. */
export function metaPollIntervalMs(mode: SourceMode): number {
  return mode === "replay" ? REPLAY_META_POLL_MS : LIVE_META_POLL_MS;
}
