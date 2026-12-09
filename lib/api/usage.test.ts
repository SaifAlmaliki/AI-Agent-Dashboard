import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import { getUsageReport, recordUsage } from "./usage.ts";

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
const RUN = { runId: "3f2b8c1e-0000-4000-8000-000000000001", agentId: "3f2b8c1e-0000-4000-8000-000000000002", source: "chat" } as const;
const ENTRY = { kind: "agent", model: "m", requests: 1, inputTokens: 10, outputTokens: 5, cachedTokens: 0, reasoningTokens: 0 } as const;

test("recordUsage posts the run and its entries", async () => {
  reply(null, 204);
  await recordUsage(AUTH, RUN, [ENTRY]);
  assert.equal(calls[0].url, "http://rca.test/v1/usage");
  assert.equal(calls[0].init.method, "POST");
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { ...RUN, entries: [ENTRY] });
});

test("recordUsage with nothing to record makes no call", async () => {
  reply(null, 204);
  await recordUsage(AUTH, RUN, []);
  assert.equal(calls.length, 0);
});

test("recordUsage never fails the run: a refusal or an unreachable rca-api is logged and swallowed", async () => {
  const logged = mock.method(console, "error", () => {});
  reply('{"detail":"The request isn\'t valid.","code":"invalid_request"}', 422);
  await recordUsage(AUTH, RUN, [ENTRY]);
  assert.deepEqual(logged.mock.calls[0].arguments, ["Couldn't save AI usage", "The request isn't valid."]);

  mock.restoreAll();
  const again = mock.method(console, "error", () => {});
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await recordUsage(AUTH, RUN, [ENTRY]);
  assert.equal(again.mock.calls.length, 1);
  assert.equal(again.mock.calls[0].arguments[0], "Couldn't save AI usage");
});

test("getUsageReport asks for the range and throws an ApiError when rca-api can't answer", async () => {
  const report = { days: 7, from: "2026-12-03" };
  reply(JSON.stringify(report));
  assert.deepEqual(await getUsageReport(AUTH, 7), report);
  assert.equal(calls[0].url, "http://rca.test/v1/usage/report?days=7");
  assert.equal(calls[0].init.method, "GET");

  mock.restoreAll();
  reply('{"detail":"Please sign in again.","code":"unauthorized"}', 401);
  await assert.rejects(getUsageReport(AUTH, 30), (error) => error instanceof ApiError && error.status === 401);

  mock.restoreAll();
  delete process.env.RCA_API_URL;
  await assert.rejects(getUsageReport(AUTH, 30), (error) => error instanceof ApiError && error.status === 503);
});
