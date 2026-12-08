import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import { disableUser, getSetupStatus, resetPassword, setRole } from "./users.ts";

let calls: { url: string; init: RequestInit }[] = [];

function reply(body: BodyInit | null, status = 200) {
  mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(body, { status });
  });
}

beforeEach(() => {
  calls = [];
  process.env.RCA_API_URL = "http://rca.test";
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

test("disableUser posts the intent to the user's disable path", async () => {
  reply('{"browsers":[{"agentId":"a","contextId":"c","sessionId":null}]}');
  const result = await disableUser({ bearer: "t" }, "u 1", "delete");
  assert.equal(calls[0].url, "http://rca.test/v1/users/u%201/disable");
  assert.equal(calls[0].init.body, JSON.stringify({ intent: "delete" }));
  assert.deepEqual(result.ok && result.data.browsers[0], { agentId: "a", contextId: "c", sessionId: null });
});

test("setRole patches and resetPassword posts, both with 204 answers", async () => {
  reply(null, 204);
  assert.deepEqual(await setRole({ bearer: "t" }, "u1", "engineer"), { ok: true, data: undefined });
  assert.equal(calls[0].init.method, "PATCH");
  assert.equal(calls[0].init.body, JSON.stringify({ role: "engineer" }));
  await resetPassword({ bearer: "t" }, "u1", "new password");
  assert.equal(calls[1].url, "http://rca.test/v1/users/u1/reset-password");
});

test("getSetupStatus is public and throws an ApiError when rca-api is down", async () => {
  reply('{"hasAdmin":false}');
  assert.deepEqual(await getSetupStatus(), { hasAdmin: false });
  assert.equal(new Headers(calls[0].init.headers).get("authorization"), null);

  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(getSetupStatus(), (error: unknown) => error instanceof ApiError && error.status === 503);
});
