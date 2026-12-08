import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { getBffJson } from "./bff.ts";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function stubFetch(handler: (input: string, init: RequestInit | undefined) => Response | Promise<Response>) {
  const calls: { input: string; init: RequestInit | undefined }[] = [];
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    calls.push({ input: String(input), init });
    return handler(String(input), init);
  }) as typeof fetch;
  return calls;
}

test("a good answer comes back as data, asked with no-store and the caller's signal", async () => {
  const calls = stubFetch(() => Response.json([{ id: 1 }]));
  const controller = new AbortController();
  const result = await getBffJson<{ id: number }[]>("/api/rca/incidents?hours=24", controller.signal);
  assert.deepEqual(result, { ok: true, data: [{ id: 1 }] });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].input, "/api/rca/incidents?hours=24");
  assert.equal(calls[0].init?.cache, "no-store");
  assert.equal(calls[0].init?.signal, controller.signal);
});

test("the signal is optional", async () => {
  stubFetch(() => Response.json({ now: "x" }));
  assert.deepEqual(await getBffJson("/api/rca/meta"), { ok: true, data: { now: "x" } });
});

test("a refused request keeps its status and never reads the body", async () => {
  stubFetch(() => new Response("not json", { status: 401 }));
  assert.deepEqual(await getBffJson("/api/rca/alarms"), { ok: false, status: 401 });
  stubFetch(() => Response.json({ error: "down" }, { status: 503 }));
  assert.deepEqual(await getBffJson("/api/rca/alarms"), { ok: false, status: 503 });
});

test("an answer that isn't JSON is a 502", async () => {
  stubFetch(() => new Response("<html>", { status: 200 }));
  assert.deepEqual(await getBffJson("/api/rca/meta"), { ok: false, status: 502 });
});

test("a network error or an abort is status 0", async () => {
  stubFetch(() => {
    throw new TypeError("fetch failed");
  });
  assert.deepEqual(await getBffJson("/api/rca/meta"), { ok: false, status: 0 });

  const controller = new AbortController();
  stubFetch((_input, init) => new Promise((_resolve, reject) => init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")))));
  const pending = getBffJson("/api/rca/meta", controller.signal);
  controller.abort();
  assert.deepEqual(await pending, { ok: false, status: 0 });
});
