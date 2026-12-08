import assert from "node:assert/strict";
import { test } from "node:test";
import { checkDismissBody, DISMISS_BODY_MAX_BYTES, parseDismissPath, parseProxyPath } from "./proxy-path.ts";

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
