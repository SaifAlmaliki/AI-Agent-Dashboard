// The decisions the lease makes, apart from the calls: pure, so a test can run them without Browserbase or rca-api.
import type { BrowserState } from "../../api/browsers.ts";
import type { ApiResult } from "../../api/client.ts";

/** Placeholder in `session_id` while a session is being created. */
export const STARTING = "starting";
/** Browserbase saves a context when its session closes, and that takes a few seconds. */
export const CONTEXT_SYNC_MS = 5_000;

export const BUSY_MESSAGE = "This agent's browser is being used by another task. Try again when it finishes.";
export const LOGIN_BUSY_MESSAGE = "The owner is signing in to a site in this agent's browser. Try again when they finish.";

/** What to tell someone who can't have the browser, by who has it. */
export const busyMessage = (heldBy: string | null) => (heldBy === "login" ? LOGIN_BUSY_MESSAGE : BUSY_MESSAGE);

/** The session whose lease is still running, or null when no session holds the browser. */
export function liveHolder(state: Pick<BrowserState, "sessionId" | "leaseExpiresAt">, now: number): string | null {
  const live = !!state.leaseExpiresAt && Date.parse(state.leaseExpiresAt) > now;
  return state.sessionId && live ? state.sessionId : null;
}

/** How long to wait before a new session can see the logins the last one saved. */
export function syncWaitMs(lastSessionEndedAt: string | null, now: number): number {
  if (!lastSessionEndedAt) return 0;
  return Math.max(0, CONTEXT_SYNC_MS - (now - Date.parse(lastSessionEndedAt)));
}

/**
 * What one read of the browser's state says about the sign-in session while the dialog is open: `ended` when the
 * session is no longer the row's or the agent is gone (404), `going` otherwise. A read that failed for another
 * reason says nothing about the session, so it counts as going.
 */
export function loginPollVerdict(state: ApiResult<Pick<BrowserState, "sessionId">>, sessionId: string): "going" | "ended" {
  if (!state.ok) return state.status === 404 ? "ended" : "going";
  return state.data.sessionId === sessionId ? "going" : "ended";
}
