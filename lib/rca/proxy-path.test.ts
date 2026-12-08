import assert from "node:assert/strict";
import { test } from "node:test";
import { checkDismissBody, DISMISS_BODY_MAX_BYTES, parseDismissPath, parseProxyPath, prepareDismiss, readCapped } from "./proxy-path.ts";

test("allowed first segments pass through, joined with slashes", () => {
  assert.equal(parseProxyPath(["meta"]), "meta");
  assert.equal(parseProxyPath(["assets", "stacker-7"]), "assets/stacker-7");
  assert.equal(parseProxyPath(["tags", "stacking:7"]), "tags/stacking:7");
  assert.equal(parseProxyPath(["series"]), "series");
  assert.equal(parseProxyPath(["alarms", "per-stacker"]), "alarms/per-stacker");
});

test("a first segment outside the allowlist is rejected", () => {
  assert.equal(parseProxyPath(["health"]), null);
  assert.equal(parseProxyPath(["stream"]), null);
  assert.equal(parseProxyPath(["Meta"]), null);
});

test("an empty path is rejected", () => {
  assert.equal(parseProxyPath([]), null);
  assert.equal(parseProxyPath([""]), null);
});

test("traversal attempts are rejected", () => {
  assert.equal(parseProxyPath(["meta", ".."]), null);
  assert.equal(parseProxyPath(["..", "meta"]), null);
  assert.equal(parseProxyPath(["assets", "..", "..", "health"]), null);
  assert.equal(parseProxyPath(["assets", "a..b"]), null);
});

test("encoded dots and slashes are rejected", () => {
  assert.equal(parseProxyPath(["assets", "%2e%2e"]), null);
  assert.equal(parseProxyPath(["assets", "%2E."]), null);
  assert.equal(parseProxyPath(["assets", ".%2e"]), null);
  assert.equal(parseProxyPath(["assets", "a%2fb"]), null);
  assert.equal(parseProxyPath(["assets", "a%5Cb"]), null);
});

test("backslashes and empty parts are rejected", () => {
  assert.equal(parseProxyPath(["assets", "a\\b"]), null);
  assert.equal(parseProxyPath(["assets", ""]), null);
  assert.equal(parseProxyPath(["assets", "", "x"]), null);
});

test("incidents, stops and anomalies are readable", () => {
  assert.equal(parseProxyPath(["stops"]), "stops");
  assert.equal(parseProxyPath(["incidents"]), "incidents");
  assert.equal(parseProxyPath(["incidents", "0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d"]), "incidents/0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d");
  assert.equal(parseProxyPath(["anomalies"]), "anomalies");
});

const ID = "0b7c1c1e-2f4a-5d6b-8c9d-0e1f2a3b4c5d";

test("dismiss path accepts only incidents/<uuid>/dismiss", () => {
  assert.equal(parseDismissPath(["incidents", ID, "dismiss"]), `incidents/${ID}/dismiss`);
  assert.equal(parseDismissPath(["incidents", ID.toUpperCase(), "dismiss"]), `incidents/${ID.toUpperCase()}/dismiss`);
  assert.equal(parseDismissPath(["incidents", "x", "dismiss"]), null);
  assert.equal(parseDismissPath(["alarms", ID, "dismiss"]), null);
  assert.equal(parseDismissPath(["incidents", ID]), null);
  assert.equal(parseDismissPath(["incidents", ID, "dismiss", "x"]), null);
  assert.equal(parseDismissPath(["incidents", ID, "resolve"]), null);
  assert.equal(parseDismissPath(["incidents", `${ID}%2f..`, "dismiss"]), null);
  assert.equal(parseDismissPath([]), null);
});

test("dismiss body limits", () => {
  assert.deepEqual(checkDismissBody("text/plain", "{}"), { ok: false, status: 415 });
  assert.deepEqual(checkDismissBody(null, "{}"), { ok: false, status: 415 });
  assert.deepEqual(checkDismissBody("application/json", JSON.stringify({ reason: "ä".repeat(1100) })), { ok: false, status: 413 });
  assert.deepEqual(checkDismissBody("application/json; charset=utf-8", "[1]"), { ok: false, status: 400 });
  assert.deepEqual(checkDismissBody("application/json", "null"), { ok: false, status: 400 });
  assert.deepEqual(checkDismissBody("application/json", "not json"), { ok: false, status: 400 });
  assert.deepEqual(checkDismissBody("application/json", ""), { ok: false, status: 400 });
});

test("a valid dismiss body is parsed; the limit is bytes, inclusive", () => {
  assert.deepEqual(checkDismissBody("Application/JSON; charset=utf-8", '{"reason":"Planned stop"}'), { ok: true, json: { reason: "Planned stop" } });
  const exact = JSON.stringify({ reason: "a".repeat(DISMISS_BODY_MAX_BYTES - '{"reason":""}'.length) });
  assert.equal(new TextEncoder().encode(exact).length, DISMISS_BODY_MAX_BYTES);
  assert.equal(checkDismissBody("application/json", exact).ok, true);
  assert.deepEqual(checkDismissBody("application/json", exact.replace('"}', 'a"}')), { ok: false, status: 413 });
});

const URL_OF_ROUTE = `http://localhost:3000/api/rca/incidents/${ID}/dismiss`;
const SEGMENTS = ["incidents", ID, "dismiss"];

function dismissRequest(init: { headers?: Record<string, string>; body?: BodyInit | null } = {}): Request {
  return new Request(URL_OF_ROUTE, {
    method: "POST",
    headers: { "content-type": "application/json", ...init.headers },
    body: init.body === undefined ? '{"reason":"Planned stop"}' : init.body,
    duplex: "half",
  } as RequestInit);
}

function chunked(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    pull(controller) {
      const next = chunks.shift();
      if (next === undefined) controller.close();
      else controller.enqueue(encoder.encode(next));
    },
  });
}

test("readCapped reads a body up to the cap, in bytes, and refuses one over it without reading the rest", async () => {
  assert.equal(await readCapped(chunked("ab", "cd"), 4), "abcd");
  assert.equal(await readCapped(chunked("abcde"), 4), null);
  assert.equal(await readCapped(chunked("ab", "cd", "e"), 4), null);
  assert.equal(await readCapped(chunked("ää"), 4), "ää");
  assert.equal(await readCapped(chunked("äää"), 4), null);
  assert.equal(await readCapped(null, 4), "");

  let pulls = 0;
  const endless = new ReadableStream<Uint8Array>({
    pull(controller) {
      pulls += 1;
      controller.enqueue(new Uint8Array(1024));
    },
  });
  assert.equal(await readCapped(endless, 2048), null);
  assert.ok(pulls < 10, `stopped reading after ${pulls} chunks`);
});

test("prepareDismiss: an unknown path is a 404 before anything is read", async () => {
  const result = await prepareDismiss(dismissRequest(), ["incidents", "x", "dismiss"]);
  assert.deepEqual(result, { ok: false, status: 404, error: "Not found." });
});

test("prepareDismiss passes a good request on with its path and the body as sent", async () => {
  const result = await prepareDismiss(dismissRequest(), SEGMENTS);
  assert.deepEqual(result, { ok: true, path: `incidents/${ID}/dismiss`, json: { reason: "Planned stop" } });
});

test("prepareDismiss: a declared length over 2 KB is a 413 without reading the body", async () => {
  const result = await prepareDismiss(dismissRequest({ headers: { "content-length": "5000" } }), SEGMENTS);
  assert.deepEqual(result, { ok: false, status: 413, error: "The request is too large." });
});

test("prepareDismiss: a chunked body over 2 KB is a 413 too (no content-length to trust)", async () => {
  const request = dismissRequest({ body: chunked('{"reason":"', "a".repeat(1500), "a".repeat(1500), '"}') });
  const result = await prepareDismiss(request, SEGMENTS);
  assert.deepEqual(result, { ok: false, status: 413, error: "The request is too large." });
});

test("prepareDismiss: wrong content type 415, not an object 400", async () => {
  const text = await prepareDismiss(dismissRequest({ headers: { "content-type": "text/plain" } }), SEGMENTS);
  assert.deepEqual(text, { ok: false, status: 415, error: "Send JSON." });
  const list = await prepareDismiss(dismissRequest({ body: "[1]" }), SEGMENTS);
  assert.deepEqual(list, { ok: false, status: 400, error: "Send a JSON object." });
});

test("prepareDismiss: an Origin that isn't this site's is a 403; none, or the same, passes", async () => {
  const other = await prepareDismiss(dismissRequest({ headers: { origin: "https://evil.example" } }), SEGMENTS);
  assert.deepEqual(other, { ok: false, status: 403, error: "Cross-site requests aren't allowed." });
  const opaque = await prepareDismiss(dismissRequest({ headers: { origin: "null" } }), SEGMENTS);
  assert.equal(opaque.ok, false);
  const wrongPort = await prepareDismiss(dismissRequest({ headers: { origin: "http://localhost:3001" } }), SEGMENTS);
  assert.equal(wrongPort.ok, false);

  assert.equal((await prepareDismiss(dismissRequest({ headers: { origin: "http://localhost:3000" } }), SEGMENTS)).ok, true);
  assert.equal((await prepareDismiss(dismissRequest(), SEGMENTS)).ok, true);
});

test("prepareDismiss: behind a proxy the forwarded host is this site too", async () => {
  const headers = { origin: "https://plant.example.com", "x-forwarded-host": "plant.example.com", "x-forwarded-proto": "https" };
  assert.equal((await prepareDismiss(dismissRequest({ headers }), SEGMENTS)).ok, true);
  const mismatch = { ...headers, origin: "https://evil.example" };
  assert.equal((await prepareDismiss(dismissRequest({ headers: mismatch }), SEGMENTS)).ok, false);
});
