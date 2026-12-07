import type { components } from "./api-types.ts";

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

const KNOWN_TYPES = new Set(["hello", "tags", "alarm", "mode", "state", "lagged"]);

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
    case "lagged":
      if (typeof value.dropped !== "number") return null;
      break;
  }
  return value as StreamMessage;
}
