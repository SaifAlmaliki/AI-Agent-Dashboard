import assert from "node:assert/strict";
import { test } from "node:test";
import { hashToken, newSessionToken } from "./tokens.ts";

test("newSessionToken is 32 bytes of base64url", () => {
  assert.match(newSessionToken(), /^[A-Za-z0-9_-]{43}$/);
});

test("newSessionToken returns a different token each time", () => {
  assert.notEqual(newSessionToken(), newSessionToken());
});

test("hashToken is SHA-256 hex", () => {
  assert.equal(hashToken("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
});
