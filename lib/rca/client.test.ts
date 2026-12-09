import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { getAlarms, getIncident, getMeta, getSeries, getStacker } from "./client.ts";

const AUTH = { bearer: "session-token" };
let calls: { url: string; init: RequestInit }[] = [];

function reply(body: BodyInit | null, status = 200) {
  mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(body, { status });
  });
}

beforeEach(() => {
  calls = [];
  process.env.RCA_API_URL = "http://rca.test/";
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

test("a plant read sends the session as the bearer, never a minted token", async () => {
  reply('{"sourceMode":"live"}');
  const result = await getMeta(AUTH);
  assert.deepEqual(result, { ok: true, data: { sourceMode: "live" } });
  assert.equal(calls[0].url, "http://rca.test/v1/meta");
  const headers = new Headers(calls[0].init.headers);
  assert.equal(headers.get("authorization"), "Bearer session-token");
  assert.equal(calls[0].init.method, "GET");
  assert.equal(calls[0].init.cache, "no-store");
});

test("query parameters go out camelCase, exactly as the contract names them", async () => {
  reply("[]");
  await getAlarms(AUTH, { includeIgnored: false, stacker: 7, hours: 24 });
  await getIncident(AUTH, "a b", { showIgnored: true, showInfo: false });
  await getSeries(AUTH, { asset: "de.sz/cp/stacking/7/E", tags: "a,b", stepS: 10 });
  assert.equal(calls[0].url, "http://rca.test/v1/alarms?includeIgnored=false&stacker=7&hours=24");
  assert.equal(calls[1].url, "http://rca.test/v1/incidents/a%20b?showIgnored=true&showInfo=false");
  assert.equal(calls[2].url, "http://rca.test/v1/series?asset=de.sz%2Fcp%2Fstacking%2F7%2FE&tags=a%2Cb&stepS=10");
});

test("a refusal comes back as its status, an unreachable service as 503", async () => {
  reply('{"detail":"stacker is not in the RCA scope","code":"out_of_scope"}', 404);
  assert.deepEqual(await getStacker(AUTH, 12), { ok: false, status: 404 });

  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  assert.deepEqual(await getMeta(AUTH), { ok: false, status: 503 });

  mock.restoreAll();
  delete process.env.RCA_API_URL;
  assert.deepEqual(await getMeta(AUTH), { ok: false, status: 503 });
});

test("a read is cut off after 5 seconds", async () => {
  reply("{}");
  const timeout = mock.method(AbortSignal, "timeout", () => new AbortController().signal);
  await getMeta(AUTH);
  assert.deepEqual(timeout.mock.calls[0].arguments, [5000]);
});
