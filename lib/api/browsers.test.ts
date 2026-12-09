import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { addSignedInHost, confirmLease, createBrowserRow, getBrowserState, leaseBrowser, releaseLease, saveCurrentUrl, signOutRow } from "./browsers.ts";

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
const AGENT = "3f2b8c1e-0000-4000-8000-000000000002";
const BASE = `http://rca.test/v1/agents/${AGENT}/browser`;
const sent = (index = 0) => JSON.parse(calls[index].init.body as string);

test("each call goes to its endpoint with the agent in the path", async () => {
  reply(null, 204);
  await leaseBrowser(AUTH, AGENT, "login", "bb-1");
  await confirmLease(AUTH, AGENT, { sessionId: "bb-2", liveViewUrl: "https://live.example", timeoutSeconds: 600 });
  await releaseLease(AUTH, AGENT, "bb-2");
  await addSignedInHost(AUTH, AGENT, "example.com");
  assert.deepEqual(
    calls.map(({ url, init }) => `${init.method} ${url}`),
    [`POST ${BASE}/lease`, `PUT ${BASE}/lease`, `POST ${BASE}/lease/release`, `POST ${BASE}/hosts`],
  );
  assert.deepEqual(sent(0), { kind: "login", held: "bb-1" });
  assert.deepEqual(sent(1), { sessionId: "bb-2", liveViewUrl: "https://live.example", timeoutSeconds: 600 });
  assert.deepEqual(sent(2), { sessionId: "bb-2" });
  assert.deepEqual(sent(3), { host: "example.com" });
});

test("a lease nobody holds is sent as held: null", async () => {
  reply(null, 204);
  await leaseBrowser(AUTH, AGENT, "agent", null);
  assert.deepEqual(sent(), { kind: "agent", held: null });
});

test("a lost lease comes back as the busy failure, not an exception", async () => {
  reply('{"detail":"This agent\'s browser is being used by another task. Try again when it finishes.","code":"browser_busy"}', 409);
  const result = await leaseBrowser(AUTH, AGENT, "agent", null);
  assert.deepEqual(result, { ok: false, status: 409, code: "browser_busy", detail: "This agent's browser is being used by another task. Try again when it finishes." });
});

test("the state, the new row and the sign-out give back what rca-api sent", async () => {
  const state = { contextId: "ctx", signedInHosts: [], sessionId: null, open: false };
  reply(JSON.stringify(state));
  assert.deepEqual(await getBrowserState(AUTH, AGENT), { ok: true, data: state });
  assert.equal(calls[0].init.method, "GET");

  mock.restoreAll();
  reply(JSON.stringify({ created: true, state }));
  assert.deepEqual(await createBrowserRow(AUTH, AGENT, "ctx"), { ok: true, data: { created: true, state } });

  mock.restoreAll();
  calls = [];
  reply(JSON.stringify({ contextId: "ctx" }));
  assert.deepEqual(await signOutRow(AUTH, AGENT), { ok: true, data: { contextId: "ctx" } });
  assert.equal(calls[0].init.method, "DELETE");
});

test("saveCurrentUrl is fire and forget: it sends at once, returns nothing and never throws", async () => {
  reply(null, 204);
  assert.equal(saveCurrentUrl(AUTH, AGENT, "bb-1", "https://example.com/a"), undefined);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, `${BASE}/current-url`);
  assert.deepEqual(sent(), { sessionId: "bb-1", url: "https://example.com/a" });

  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  const unhandled = mock.fn();
  process.once("unhandledRejection", unhandled);
  saveCurrentUrl(AUTH, AGENT, "bb-1", "https://example.com/b");
  await new Promise((resolve) => setImmediate(resolve));
  process.off("unhandledRejection", unhandled);
  assert.equal(unhandled.mock.calls.length, 0);
});

test("a missing RCA_API_URL is a 503 unreachable failure", async () => {
  delete process.env.RCA_API_URL;
  const result = await getBrowserState(AUTH, AGENT);
  assert.equal(result.ok, false);
  assert.equal(!result.ok && result.status, 503);
});
