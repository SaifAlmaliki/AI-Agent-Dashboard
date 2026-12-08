import type { components } from "@/lib/api/types";

export type StackerState = components["schemas"]["StackerState"];
export type TagPoint = components["schemas"]["TagPoint"];
export type StreamMessage = components["schemas"]["StreamMessage"];
export type SourceMode = components["schemas"]["Meta"]["source_mode"];

export type StreamData = {
  states: Map<number, StackerState>;
  lastTags: Map<string, TagPoint>;
  sourceMode: SourceMode | null;
};

export function initialStreamData(): StreamData {
  return { states: new Map(), lastTags: new Map(), sourceMode: null };
}

export function tagKey(assetPath: string, tag: string): string {
  return `${assetPath}|${tag}`;
}

/**
 * Applies one message and returns the next data. Maps are copied, never changed in place, and the
 * same object comes back when a message changes nothing (lagged, alarm, mode, unknown types).
 */
export function applyStreamMessage(prev: StreamData, msg: StreamMessage): StreamData {
  switch (msg.type) {
    case "hello":
      return {
        ...prev,
        states: new Map(msg.states.map((state) => [state.stacker, state])),
        sourceMode: msg.source_mode,
      };
    case "state": {
      const states = new Map(prev.states);
      states.set(msg.item.stacker, msg.item);
      return { ...prev, states };
    }
    case "tags": {
      if (msg.items.length === 0) return prev;
      const lastTags = new Map(prev.lastTags);
      for (const point of msg.items) lastTags.set(tagKey(point.asset_path, point.tag), point);
      return { ...prev, lastTags };
    }
    default:
      return prev;
  }
}

/** The WebSocket address: the token always, `assets` only when there are some. */
export function streamUrl(baseUrl: string, token: string, assets: string[]): string {
  const separator = baseUrl.includes("?") ? "&" : "?";
  const assetsPart = assets.length > 0 ? `&assets=${assets.join(",")}` : "";
  return `${baseUrl}${separator}token=${encodeURIComponent(token)}${assetsPart}`;
}

const KNOWN_TYPES = new Set(["hello", "tags", "alarm", "mode", "state", "incident", "anomaly", "lagged"]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Reads one WebSocket frame. Anything that isn't valid JSON, has an unknown type or lacks its payload gives null. */
export function parseStreamMessage(raw: string): StreamMessage | null {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!isRecord(value) || typeof value.type !== "string" || !KNOWN_TYPES.has(value.type)) return null;
  switch (value.type) {
    case "hello":
      if (!Array.isArray(value.states) || (value.source_mode !== "live" && value.source_mode !== "replay")) return null;
      break;
    case "tags":
      if (!Array.isArray(value.items)) return null;
      break;
    case "state":
    case "alarm":
    case "mode":
      if (!isRecord(value.item)) return null;
      if (value.type === "state" && typeof value.item.stacker !== "number") return null;
      break;
    case "incident":
    case "anomaly":
      if (!isRecord(value.item) || typeof value.item.id !== "string") return null;
      break;
    case "lagged":
      if (typeof value.dropped !== "number") return null;
      break;
  }
  return value as StreamMessage;
}

export type StreamHealth = "connected" | "reconnecting" | "signed-out";

export function streamHealth(input: { connected: boolean; signedOut: boolean }): StreamHealth {
  if (input.signedOut) return "signed-out";
  return input.connected ? "connected" : "reconnecting";
}

/**
 * True once the socket has been down for longer than the freshness window (`meta.freshness_s`).
 * `downSince` is a `Date.now()` value, or null while connected.
 */
export function isStreamStale(downSince: number | null, now: number, freshnessS: number): boolean {
  return downSince !== null && now - downSince > freshnessS * 1000;
}

/** What the tiles show while the socket is down for too long: the last state can't be confirmed any more, so "No data". */
export function displayStates(states: StackerState[], stale: boolean): StackerState[] {
  if (!stale) return states;
  return states.map((state) => (state.status === "unconfirmed" ? state : { ...state, status: "unconfirmed" }));
}

/** Longest wait before reconnecting after repeated `lagged` notices. */
export const MAX_LAGGED_DELAY_MS = 30_000;
/** `lagged` notices further apart than this are independent: the next one reconnects at once again. */
export const LAGGED_CALM_MS = 30_000;

/**
 * How long to wait before reconnecting after a `lagged` notice. The first one reconnects at once (the new `hello` heals
 * the gap); while the server keeps dropping messages for this client (notices closer than `LAGGED_CALM_MS`) every
 * reconnect waits twice as long as the last, 1 s up to `MAX_LAGGED_DELAY_MS`, so a slow client doesn't hammer the server.
 */
export function laggedReconnectDelayMs(lastLaggedAt: number | null, lastDelayMs: number, now: number): number {
  if (lastLaggedAt === null || now - lastLaggedAt > LAGGED_CALM_MS) return 0;
  return Math.min(Math.max(lastDelayMs * 2, 1000), MAX_LAGGED_DELAY_MS);
}
