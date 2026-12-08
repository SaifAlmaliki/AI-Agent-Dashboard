import type { StreamMessage } from "./stream.ts";

/** The clock and timers a throttle uses; the browser's by default, a hand-moved fake in tests. */
export type Timers = {
  now: () => number;
  setTimeout: (fn: () => void, ms: number) => unknown;
  clearTimeout: (id: unknown) => void;
};

const BROWSER_TIMERS: Timers = {
  now: () => Date.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (id) => clearTimeout(id as ReturnType<typeof setTimeout>),
};

/** How often an open incident page re-reads itself at most. */
export const INCIDENT_REFRESH_MS = 5000;

/**
 * Runs `run` at most once per `intervalMs`. A trigger after a quiet interval runs at once; triggers inside the interval
 * collapse into one trailing run at the end of it, so the last update is never lost.
 */
export function createThrottle(run: () => void, intervalMs: number, timers: Timers = BROWSER_TIMERS) {
  let lastRun = -Infinity;
  let pending: unknown = null;

  const fire = () => {
    pending = null;
    lastRun = timers.now();
    run();
  };

  return {
    trigger() {
      if (pending !== null) return;
      const wait = lastRun + intervalMs - timers.now();
      if (wait <= 0) fire();
      else pending = timers.setTimeout(fire, wait);
    },
    cancel() {
      if (pending !== null) timers.clearTimeout(pending);
      pending = null;
    },
  };
}

/**
 * Decides when an open incident page re-reads itself: on an `incident` frame for this incident, and on every `hello`
 * after the first (the socket reconnected after a drop, a `lagged` notice or a hidden tab, so frames may have been missed;
 * the first `hello` is the page's own connection and the server render is newer than it). All refreshes go through
 * one throttle.
 */
export function createIncidentRefresh(id: string, refresh: () => void, intervalMs: number = INCIDENT_REFRESH_MS, timers?: Timers) {
  const throttle = createThrottle(refresh, intervalMs, timers);
  let hellos = 0;
  return {
    onMessage(msg: StreamMessage) {
      if (msg.type === "hello") {
        hellos += 1;
        if (hellos > 1) throttle.trigger();
      } else if (msg.type === "incident" && msg.item.id === id) {
        throttle.trigger();
      }
    },
    cancel: throttle.cancel,
  };
}
