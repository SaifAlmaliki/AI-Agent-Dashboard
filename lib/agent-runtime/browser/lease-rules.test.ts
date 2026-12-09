import assert from "node:assert/strict";
import { test } from "node:test";
import { BUSY_MESSAGE, LOGIN_BUSY_MESSAGE, busyMessage, liveHolder, loginPollVerdict, syncWaitMs } from "./lease-rules.ts";

const NOW = Date.parse("2026-12-09T12:00:00Z");
const IN_A_MINUTE = "2026-12-09T12:01:00Z";
const A_MINUTE_AGO = "2026-12-09T11:59:00Z";

test("the busy message says who has the browser", () => {
  assert.equal(busyMessage("login"), LOGIN_BUSY_MESSAGE);
  assert.equal(LOGIN_BUSY_MESSAGE, "The owner is signing in to a site in this agent's browser. Try again when they finish.");
  for (const kind of ["agent", null] as const) assert.equal(busyMessage(kind), BUSY_MESSAGE);
  assert.equal(BUSY_MESSAGE, "This agent's browser is being used by another task. Try again when it finishes.");
});

test("only a session with a live lease holds the browser", () => {
  assert.equal(liveHolder({ sessionId: "bb-1", leaseExpiresAt: IN_A_MINUTE }, NOW), "bb-1");
  assert.equal(liveHolder({ sessionId: "starting", leaseExpiresAt: IN_A_MINUTE }, NOW), "starting");
  assert.equal(liveHolder({ sessionId: "bb-1", leaseExpiresAt: A_MINUTE_AGO }, NOW), null);
  assert.equal(liveHolder({ sessionId: "bb-1", leaseExpiresAt: null }, NOW), null);
  assert.equal(liveHolder({ sessionId: null, leaseExpiresAt: IN_A_MINUTE }, NOW), null);
});

test("a context needs a few seconds to save after its session closed", () => {
  assert.equal(syncWaitMs(null, NOW), 0);
  assert.equal(syncWaitMs("2026-12-09T11:59:00Z", NOW), 0);
  assert.equal(syncWaitMs("2026-12-09T11:59:58Z", NOW), 3_000);
});

test("the sign-in poll stops when the session is gone or the agent is, and shrugs off a blip", () => {
  const ok = (sessionId: string | null) => ({ ok: true as const, data: { sessionId } });
  const failed = (status: number) => ({ ok: false as const, status, code: "x", detail: "x" });
  assert.equal(loginPollVerdict(ok("bb-1"), "bb-1"), "going");
  assert.equal(loginPollVerdict(ok(null), "bb-1"), "ended");
  assert.equal(loginPollVerdict(ok("bb-2"), "bb-1"), "ended");
  assert.equal(loginPollVerdict(failed(404), "bb-1"), "ended");
  assert.equal(loginPollVerdict(failed(503), "bb-1"), "going");
  assert.equal(loginPollVerdict(failed(500), "bb-1"), "going");
});
