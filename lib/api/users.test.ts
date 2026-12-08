import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import {
  MAX_EMAIL_LENGTH,
  MAX_NAME_LENGTH,
  MISSING_USER,
  createUserProblem,
  disableUser,
  getSetupStatus,
  resetPassword,
  setRole,
  userIdProblem,
} from "./users.ts";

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

test("the length limits are the ones rca-api enforces", () => {
  const spec = JSON.parse(readFileSync("services/rca-service/openapi.json", "utf8"));
  const properties = spec.components.schemas.CreateUserIn.properties;
  assert.equal(properties.name.maxLength, MAX_NAME_LENGTH);
  assert.equal(properties.email.maxLength, MAX_EMAIL_LENGTH);
});

test("createUserProblem gives a user-facing message for input rca-api would refuse as invalid", () => {
  assert.equal(createUserProblem({ name: "Ada", email: "ada@example.com" }), null);
  assert.equal(createUserProblem({ name: "a".repeat(MAX_NAME_LENGTH), email: "a@b.co" }), null);
  assert.equal(createUserProblem({ name: "x".repeat(MAX_NAME_LENGTH + 1), email: "a@b.co" }), "Use a shorter name.");
  assert.equal(
    createUserProblem({ name: "Ada", email: `${"a".repeat(MAX_EMAIL_LENGTH)}@b.co` }),
    "Enter a valid email address.",
  );
});

test("userIdProblem is today's missing-user message for an empty or non-string id", () => {
  assert.equal(userIdProblem("u1"), null);
  for (const id of ["", undefined, null, 5]) assert.equal(userIdProblem(id), MISSING_USER);
});
