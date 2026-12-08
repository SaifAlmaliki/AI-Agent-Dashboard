import assert from "node:assert/strict";
import { test } from "node:test";
import { LIVE_META_POLL_MS, metaPollIntervalMs, REPLAY_META_POLL_MS } from "./meta.ts";

test("the meta poll runs every 5 s in replay and every 30 s in live mode", () => {
  assert.equal(REPLAY_META_POLL_MS, 5000);
  assert.equal(LIVE_META_POLL_MS, 30_000);
  assert.equal(metaPollIntervalMs("replay"), 5000);
  assert.equal(metaPollIntervalMs("live"), 30_000);
});
