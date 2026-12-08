import assert from "node:assert/strict";
import { test } from "node:test";
import { createIncidentRefresh, createPauseGate, createThrottle, type Timers } from "./live-refresh.ts";
import type { StreamMessage } from "./stream.ts";

/** A clock and timer queue the test moves by hand. */
function fakeTimers() {
  let now = 1_000_000;
  let nextId = 1;
  const pending = new Map<number, { at: number; fn: () => void }>();
  const timers: Timers = {
    now: () => now,
    setTimeout: (fn, ms) => {
      const id = nextId++;
      pending.set(id, { at: now + ms, fn });
      return id;
    },
    clearTimeout: (id) => {
      pending.delete(id as number);
    },
  };
  return {
    timers,
    pending: () => pending.size,
    advance(ms: number) {
      const target = now + ms;
      for (;;) {
        const due = [...pending].filter(([, t]) => t.at <= target).sort((a, b) => a[1].at - b[1].at)[0];
        if (!due) break;
        pending.delete(due[0]);
        now = due[1].at;
        due[1].fn();
      }
      now = target;
    },
  };
}

test("the first trigger runs at once, later ones inside the interval wait for one trailing run", () => {
  const clock = fakeTimers();
  let runs = 0;
  const throttle = createThrottle(() => (runs += 1), 5000, clock.timers);
  throttle.trigger();
  assert.equal(runs, 1);
  clock.advance(1000);
  throttle.trigger();
  clock.advance(1000);
  throttle.trigger();
  assert.equal(runs, 1, "no second run inside the interval");
  assert.equal(clock.pending(), 1, "one trailing run is scheduled, not one per trigger");
  clock.advance(2999);
  assert.equal(runs, 1);
  clock.advance(1);
  assert.equal(runs, 2, "the trailing run happens when 5 s have passed since the last run");
  assert.equal(clock.pending(), 0);
});

test("a trigger after a quiet interval runs at once again", () => {
  const clock = fakeTimers();
  let runs = 0;
  const throttle = createThrottle(() => (runs += 1), 5000, clock.timers);
  throttle.trigger();
  clock.advance(5000);
  throttle.trigger();
  assert.equal(runs, 2);
  assert.equal(clock.pending(), 0);
});

test("runs are never closer than the interval, even under a steady stream of triggers", () => {
  const clock = fakeTimers();
  const at: number[] = [];
  const throttle = createThrottle(() => at.push(clock.timers.now()), 5000, clock.timers);
  for (let i = 0; i < 60; i += 1) {
    throttle.trigger();
    clock.advance(1000);
  }
  clock.advance(5000);
  assert.ok(at.length >= 10 && at.length <= 13, `runs: ${at.length}`);
  for (let i = 1; i < at.length; i += 1) assert.ok(at[i] - at[i - 1] >= 5000);
});

test("cancel drops the trailing run", () => {
  const clock = fakeTimers();
  let runs = 0;
  const throttle = createThrottle(() => (runs += 1), 5000, clock.timers);
  throttle.trigger();
  throttle.trigger();
  throttle.cancel();
  clock.advance(10_000);
  assert.equal(runs, 1);
  assert.equal(clock.pending(), 0);
});

const ID = "11111111-1111-4111-8111-111111111111";
const OTHER = "22222222-2222-4222-8222-222222222222";

function incidentFrame(id: string): StreamMessage {
  return {
    type: "incident",
    item: { id, stacker: 7, status: "open", started_at: "2026-11-19T12:00:00Z", ended_at: null, downtime_s: 0, stop_count: 1, manual: false, title: "t", source: "replay" },
  };
}

const hello = { type: "hello", source_mode: "replay", states: [] } as unknown as StreamMessage;
const tags = { type: "tags", items: [] } as unknown as StreamMessage;

test("an incident frame for another incident, and other frame types, never refresh", () => {
  const clock = fakeTimers();
  let refreshes = 0;
  const live = createIncidentRefresh(ID, () => (refreshes += 1), 5000, clock.timers);
  live.onMessage(incidentFrame(OTHER));
  live.onMessage(tags);
  clock.advance(10_000);
  assert.equal(refreshes, 0);
});

test("a frame for this incident refreshes, throttled to one per 5 s with a trailing refresh", () => {
  const clock = fakeTimers();
  let refreshes = 0;
  const live = createIncidentRefresh(ID, () => (refreshes += 1), 5000, clock.timers);
  live.onMessage(incidentFrame(ID));
  assert.equal(refreshes, 1);
  clock.advance(500);
  live.onMessage(incidentFrame(ID));
  live.onMessage(incidentFrame(ID));
  assert.equal(refreshes, 1);
  clock.advance(4500);
  assert.equal(refreshes, 2, "the last update is not lost");
});

test("the first hello is the page's own connection and is ignored; every later hello refreshes", () => {
  const clock = fakeTimers();
  let refreshes = 0;
  const live = createIncidentRefresh(ID, () => (refreshes += 1), 5000, clock.timers);
  live.onMessage(hello);
  assert.equal(refreshes, 0);
  live.onMessage(hello);
  assert.equal(refreshes, 1, "a reconnect may have missed frames");
  live.onMessage(hello);
  assert.equal(refreshes, 1, "still throttled");
  clock.advance(5000);
  assert.equal(refreshes, 2);
});

test("cancel stops a pending refresh", () => {
  const clock = fakeTimers();
  let refreshes = 0;
  const live = createIncidentRefresh(ID, () => (refreshes += 1), 5000, clock.timers);
  live.onMessage(incidentFrame(ID));
  live.onMessage(incidentFrame(ID));
  live.cancel();
  clock.advance(10_000);
  assert.equal(refreshes, 1);
});

test("while paused nothing refreshes, not even the trailing run; resume runs it once if an update was missed", () => {
  const clock = fakeTimers();
  let refreshes = 0;
  const live = createIncidentRefresh(ID, () => (refreshes += 1), 5000, clock.timers);
  live.onMessage(incidentFrame(ID));
  assert.equal(refreshes, 1);
  live.onMessage(incidentFrame(ID));
  live.pause();
  live.onMessage(incidentFrame(ID));
  live.onMessage(hello);
  clock.advance(20_000);
  assert.equal(refreshes, 1, "paused: the page under an open dialog stays as it is");
  live.resume();
  assert.equal(refreshes, 2, "one refresh for everything missed");
  clock.advance(20_000);
  assert.equal(refreshes, 2);
});

test("resume without a missed update refreshes nothing; a pending trailing run counts as missed", () => {
  const clock = fakeTimers();
  let refreshes = 0;
  const live = createIncidentRefresh(ID, () => (refreshes += 1), 5000, clock.timers);
  live.pause();
  live.resume();
  assert.equal(refreshes, 0);

  live.onMessage(incidentFrame(ID));
  live.onMessage(incidentFrame(ID));
  assert.equal(refreshes, 1);
  live.pause();
  clock.advance(1000);
  live.resume();
  assert.equal(refreshes, 1, "inside the interval: the trailing run is back, not an immediate one");
  clock.advance(4000);
  assert.equal(refreshes, 2);
});

test("the pause gate is paused while anyone holds it, tells subscribers, and a release works once", () => {
  const gate = createPauseGate();
  const seen: boolean[] = [];
  const unsubscribe = gate.subscribe((paused) => seen.push(paused));
  assert.equal(gate.paused(), false);
  const first = gate.pause();
  const second = gate.pause();
  assert.deepEqual(seen, [true]);
  first();
  first();
  assert.equal(gate.paused(), true, "the second holder is still there");
  second();
  assert.equal(gate.paused(), false);
  assert.deepEqual(seen, [true, false]);
  unsubscribe();
  gate.pause();
  assert.deepEqual(seen, [true, false]);
});
