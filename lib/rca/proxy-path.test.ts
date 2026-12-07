import assert from "node:assert/strict";
import { test } from "node:test";
import { parseProxyPath } from "./proxy-path.ts";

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
