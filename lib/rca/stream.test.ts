import assert from "node:assert/strict";
import { test } from "node:test";
import type { components } from "@/lib/api/types";
import {
  applyStreamMessage,
  displayStates,
  initialStreamData,
  isStreamStale,
  LAGGED_CALM_MS,
  laggedReconnectDelayMs,
  MAX_LAGGED_DELAY_MS,
  parseStreamMessage,
  streamHealth,
  streamUrl,
  tagKey,
} from "./stream.ts";

type StackerState = components["schemas"]["StackerState"];
type TagPoint = components["schemas"]["TagPoint"];
type StreamMessage = components["schemas"]["StreamMessage"];

function state(stacker: number, status: StackerState["status"], alarms = 0): StackerState {
  return {
    stacker,
    status,
    active_alarms: alarms,
    last_seen: "2026-11-19T10:00:00Z",
    packml_mode: null,
    packml_state: null,
    since: null,
    top_alarm: null,
  };
}

function point(tag: string, value: number, asset = "stacking/7"): TagPoint {
  return {
    asset_path: asset,
    tag,
    value,
    unit: null,
    quality: "good",
    clock_skew: false,
    raw_key: tag,
    source: "mqtt",
    timestamp: "2026-11-19T10:00:00Z",
    gateway_ts: "2026-11-19T10:00:00Z",
  };
}

test("hello replaces every state and sets the source mode", () => {
  const before = applyStreamMessage(initialStreamData(), {
    type: "hello",
    source_mode: "live",
    states: [state(1, "running"), state(2, "running")],
  });
  const after = applyStreamMessage(before, {
    type: "hello",
    source_mode: "replay",
    states: [state(3, "stopped")],
  });
  assert.deepEqual([...after.states.keys()], [3]);
  assert.equal(after.states.get(3)?.status, "stopped");
  assert.equal(after.sourceMode, "replay");
  assert.equal(before.states.size, 2, "the previous value is not changed");
});

test("state updates one stacker and keeps the others", () => {
  const start = applyStreamMessage(initialStreamData(), {
    type: "hello",
    source_mode: "live",
    states: [state(1, "running"), state(2, "running")],
  });
  const next = applyStreamMessage(start, { type: "state", item: state(2, "stopped", 3) });
  assert.equal(next.states.get(1)?.status, "running");
  assert.equal(next.states.get(2)?.status, "stopped");
  assert.equal(next.states.get(2)?.active_alarms, 3);
  assert.equal(next.sourceMode, "live");
  assert.notEqual(next.states, start.states);
  assert.equal(start.states.get(2)?.status, "running");
});

test("tags updates the latest point per asset and tag", () => {
  const start = applyStreamMessage(initialStreamData(), {
    type: "tags",
    items: [point("speed", 1), point("speed", 2, "stacking/8")],
  });
  assert.equal(start.lastTags.size, 2);
  const next = applyStreamMessage(start, { type: "tags", items: [point("speed", 5), point("load", 9)] });
  assert.equal(next.lastTags.get(tagKey("stacking/7", "speed"))?.value, 5);
  assert.equal(next.lastTags.get("stacking/7|load")?.value, 9);
  assert.equal(next.lastTags.get("stacking/8|speed")?.value, 2);
  assert.equal(start.lastTags.get("stacking/7|speed")?.value, 1);
});

test("tags keeps the same data when it carries nothing", () => {
  const start = initialStreamData();
  assert.equal(applyStreamMessage(start, { type: "tags", items: [] }), start);
});

test("lagged, alarm and mode leave the data as it is", () => {
  const start = applyStreamMessage(initialStreamData(), {
    type: "hello",
    source_mode: "live",
    states: [state(1, "running")],
  });
  assert.equal(applyStreamMessage(start, { type: "lagged", dropped: 12 }), start);
  assert.equal(
    applyStreamMessage(start, {
      type: "mode",
      item: {
        kind: "mode",
        asset_path: "stacking/7",
        mode: "automatic",
        source: "mqtt",
        stacker: 7,
        state: "activated",
        timestamp: "2026-11-19T10:00:00Z",
      },
    }),
    start,
  );
});

test("an unknown message type leaves the data as it is", () => {
  const start = initialStreamData();
  const unknown = { type: "surprise", item: {} } as unknown as Parameters<typeof applyStreamMessage>[1];
  assert.equal(applyStreamMessage(start, unknown), start);
});

test("parseStreamMessage accepts known types and ignores everything else", () => {
  assert.deepEqual(parseStreamMessage('{"type":"lagged","dropped":3}'), { type: "lagged", dropped: 3 });
  assert.equal(parseStreamMessage("not json"), null);
  assert.equal(parseStreamMessage("null"), null);
  assert.equal(parseStreamMessage("[1,2]"), null);
  assert.equal(parseStreamMessage('{"type":"surprise"}'), null);
  assert.equal(parseStreamMessage('{"no":"type"}'), null);
  assert.equal(parseStreamMessage('{"type":"hello","states":"nope"}'), null);
  assert.equal(parseStreamMessage('{"type":"state"}'), null);
  assert.equal(parseStreamMessage('{"type":"tags","items":{}}'), null);
});

test("incident and anomaly frames parse; missing id is rejected", () => {
  const id = "0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d";
  assert.deepEqual(parseStreamMessage(JSON.stringify({ type: "incident", item: { id, status: "open" } })), {
    type: "incident",
    item: { id, status: "open" },
  });
  assert.deepEqual(parseStreamMessage(JSON.stringify({ type: "anomaly", item: { id } })), { type: "anomaly", item: { id } });
  assert.equal(parseStreamMessage('{"type":"incident"}'), null);
  assert.equal(parseStreamMessage('{"type":"incident","item":{}}'), null);
  assert.equal(parseStreamMessage('{"type":"incident","item":{"id":7}}'), null);
  assert.equal(parseStreamMessage('{"type":"anomaly","item":[]}'), null);
  assert.equal(parseStreamMessage('{"type":"anomaly","item":{"tag":"x"}}'), null);
});

test("incident and anomaly messages leave the stream data as it is", () => {
  const start = initialStreamData();
  const item = { id: "0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d" };
  assert.equal(applyStreamMessage(start, { type: "incident", item } as unknown as StreamMessage), start);
  assert.equal(applyStreamMessage(start, { type: "anomaly", item } as unknown as StreamMessage), start);
});

test("streamUrl adds the token and leaves out empty assets", () => {
  assert.equal(streamUrl("ws://127.0.0.1:8000/v1/stream", "a.b+c/d=", []), "ws://127.0.0.1:8000/v1/stream?token=a.b%2Bc%2Fd%3D");
  assert.equal(
    streamUrl("ws://127.0.0.1:8000/v1/stream", "t", ["stacking/7", "stacking/8"]),
    "ws://127.0.0.1:8000/v1/stream?token=t&assets=stacking/7,stacking/8",
  );
  assert.equal(streamUrl("wss://x.test/s?v=1", "t", []), "wss://x.test/s?v=1&token=t");
});


test("streamHealth names the three situations", () => {
  assert.equal(streamHealth({ connected: true, signedOut: false }), "connected");
  assert.equal(streamHealth({ connected: false, signedOut: false }), "reconnecting");
  assert.equal(streamHealth({ connected: false, signedOut: true }), "signed-out");
  assert.equal(streamHealth({ connected: true, signedOut: true }), "signed-out");
});

test("isStreamStale only after the socket was down longer than the freshness window", () => {
  assert.equal(isStreamStale(null, 1_000_000, 300), false);
  assert.equal(isStreamStale(1_000_000, 1_000_000 + 300_000, 300), false);
  assert.equal(isStreamStale(1_000_000, 1_000_000 + 300_001, 300), true);
});

test("displayStates turns every status into unconfirmed once stale, and keeps the rest", () => {
  const states = [state(1, "running", 2), state(2, "stopped"), state(3, "unconfirmed")];
  assert.equal(displayStates(states, false), states);
  const shown = displayStates(states, true);
  assert.deepEqual(shown.map((s) => s.status), ["unconfirmed", "unconfirmed", "unconfirmed"]);
  assert.equal(shown[0].active_alarms, 2);
  assert.equal(states[0].status, "running");
  assert.equal(shown[2], states[2]);
});

test("a lagged reconnect is immediate the first time and backs off while laggeds keep coming", () => {
  assert.equal(laggedReconnectDelayMs(null, 0, 1_000_000), 0);

  let at = 1_000_000;
  let delay = laggedReconnectDelayMs(null, 0, at);
  const seen: number[] = [delay];
  for (let i = 0; i < 8; i++) {
    at += 2000;
    delay = laggedReconnectDelayMs(at - 2000, delay, at);
    seen.push(delay);
  }
  assert.deepEqual(seen, [0, 1000, 2000, 4000, 8000, 16_000, MAX_LAGGED_DELAY_MS, MAX_LAGGED_DELAY_MS, MAX_LAGGED_DELAY_MS]);
  assert.equal(MAX_LAGGED_DELAY_MS, 30_000);
});

test("a lagged after a calm period starts over with an immediate reconnect", () => {
  assert.equal(laggedReconnectDelayMs(1_000_000, 8000, 1_000_000 + LAGGED_CALM_MS + 1), 0);
  assert.equal(laggedReconnectDelayMs(1_000_000, 8000, 1_000_000 + LAGGED_CALM_MS), 16_000);
});
