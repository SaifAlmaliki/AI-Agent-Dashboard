import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import { UNREACHABLE_MESSAGE } from "./messages.ts";
import {
  COULD_NOT_CREATE,
  COULD_NOT_DELETE,
  COULD_NOT_SAVE,
  INVALID_SELECTION,
  MISSING_AGENT,
  createFailureMessage,
  deleteAgentRow,
  deleteFailureMessage,
  getUserAgent,
  saveFailureMessage,
  updateAgent,
} from "./agents.ts";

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

const AUTH = { bearer: "t" };
const NOT_FOUND = '{"detail":"This agent no longer exists.","code":"not_found"}';

test("getUserAgent asks rca-api for that one agent, and a 404 is undefined", async () => {
  const agent = { id: "a1", userId: "u1", name: "Ada", avatar: "owl", color: "blue", instructions: null, createdAt: "t", updatedAt: "t" };
  reply(JSON.stringify(agent));
  assert.deepEqual(await getUserAgent(AUTH, "a1"), agent);
  assert.equal(calls[0].url, "http://rca.test/v1/agents/a1");
  assert.equal(calls[0].init.method, "GET");

  mock.restoreAll();
  reply(NOT_FOUND, 404);
  assert.equal(await getUserAgent(AUTH, "gone"), undefined);
});

test("getUserAgent throws an ApiError when rca-api can't answer or refuses, so pages show the message instead of a 404", async () => {
  reply('{"detail":"Something went wrong.","code":"internal"}', 500);
  await assert.rejects(getUserAgent(AUTH, "a2"), (error) => error instanceof ApiError && error.status === 500);

  mock.restoreAll();
  reply('{"detail":"Please sign in again.","code":"unauthorized"}', 401);
  await assert.rejects(getUserAgent(AUTH, "a3"), (error) => error instanceof ApiError && error.status === 401);

  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(getUserAgent(AUTH, "a4"), (error) => error instanceof ApiError && error.status === 503);
});

test("update sends only the given fields, and delete is one DELETE", async () => {
  reply("{}");
  await updateAgent(AUTH, "a1", { instructions: "" });
  assert.equal(calls[0].url, "http://rca.test/v1/agents/a1");
  assert.equal(calls[0].init.method, "PATCH");
  assert.equal(calls[0].init.body, '{"instructions":""}');

  mock.restoreAll();
  reply('{"browser":{"contextId":"c","sessionId":null}}');
  assert.deepEqual(await deleteAgentRow(AUTH, "a1"), { ok: true, data: { browser: { contextId: "c", sessionId: null } } });
});

test("a failed create shows the rule message for a 400, the retry text for 503, the selection text for 422, and a fixed sentence otherwise", () => {
  const failure = (status: number, detail: string) => ({ status, detail });
  assert.equal(createFailureMessage(failure(400, "Please give your agent a name.")), "Please give your agent a name.");
  assert.equal(createFailureMessage(failure(503, "The service isn't reachable.")), UNREACHABLE_MESSAGE);
  assert.equal(createFailureMessage(failure(422, "The request isn't valid.")), INVALID_SELECTION);
  for (const status of [401, 403, 404, 409, 500]) assert.equal(createFailureMessage(failure(status, "Something went wrong.")), COULD_NOT_CREATE, String(status));
  assert.equal(COULD_NOT_CREATE, "Could not create your agent. Please try again.");
  assert.equal(INVALID_SELECTION, "Invalid selection. Please try again.");
});

test("a failed save also explains a missing agent, a failed delete explains only that", () => {
  const failure = (status: number, detail: string) => ({ status, detail });
  assert.equal(saveFailureMessage(failure(404, MISSING_AGENT)), "This agent no longer exists.");
  assert.equal(saveFailureMessage(failure(400, "Name must be 40 characters or fewer.")), "Name must be 40 characters or fewer.");
  assert.equal(saveFailureMessage(failure(503, "x")), UNREACHABLE_MESSAGE);
  assert.equal(saveFailureMessage(failure(500, "x")), COULD_NOT_SAVE);
  assert.equal(COULD_NOT_SAVE, "Could not save your changes. Please try again.");

  assert.equal(deleteFailureMessage(failure(404, MISSING_AGENT)), "This agent no longer exists.");
  assert.equal(deleteFailureMessage(failure(503, "x")), UNREACHABLE_MESSAGE);
  for (const status of [400, 401, 403, 409, 422, 500]) assert.equal(deleteFailureMessage(failure(status, "x")), COULD_NOT_DELETE, String(status));
  assert.equal(COULD_NOT_DELETE, "Could not delete this agent. Please try again.");
});
