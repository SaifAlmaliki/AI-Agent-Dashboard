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
    /** Drops the trailing run; true when there was one. */
    cancel(): boolean {
      const dropped = pending !== null;
      if (pending !== null) timers.clearTimeout(pending);
      pending = null;
      return dropped;
    },
  };
}

/**
 * Decides when an open incident page re-reads itself: on an `incident` frame for this incident, and on every `hello`
 * after the first (the socket reconnected after a drop, a `lagged` notice or a hidden tab, so frames may have been missed;
 * the first `hello` is the page's own connection and the server render is newer than it). All refreshes go through
 * one throttle.
 *
 * `pause()` holds every refresh back (a dialog is open and a re-render would pull the page from under it); what arrived or
 * was waiting meanwhile is remembered, and `resume()` runs one refresh for it, still throttled.
 */
export function createIncidentRefresh(id: string, refresh: () => void, intervalMs: number = INCIDENT_REFRESH_MS, timers?: Timers) {
  const throttle = createThrottle(refresh, intervalMs, timers);
  let hellos = 0;
  let paused = false;
  let missed = false;

  const request = () => {
    if (paused) missed = true;
    else throttle.trigger();
  };

  return {
    onMessage(msg: StreamMessage) {
      if (msg.type === "hello") {
        hellos += 1;
        if (hellos > 1) request();
      } else if (msg.type === "incident" && msg.item.id === id) {
        request();
      }
    },
    pause() {
      paused = true;
      if (throttle.cancel()) missed = true;
    },
    resume() {
      paused = false;
      if (!missed) return;
      missed = false;
      throttle.trigger();
    },
    cancel() {
      throttle.cancel();
    },
  };
}

/**
 * A shared "hold the page still" switch: whoever needs the page not to re-render under the user (an open dialog) calls
 * `pause()` and keeps the returned release; the page is paused until every holder has released. Subscribers hear each change.
 */
export function createPauseGate() {
  let holders = 0;
  const listeners = new Set<(paused: boolean) => void>();
  const change = (delta: 1 | -1) => {
    const before = holders > 0;
    holders += delta;
    const after = holders > 0;
    if (before !== after) for (const listener of listeners) listener(after);
  };
  return {
    paused: () => holders > 0,
    pause(): () => void {
      change(1);
      let released = false;
      return () => {
        if (released) return;
        released = true;
        change(-1);
      };
    },
    subscribe(listener: (paused: boolean) => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

/** The one gate of an incident page: the dismiss dialog holds it while open, `IncidentLiveRefresh` obeys it. */
export const incidentPageGate = createPauseGate();
