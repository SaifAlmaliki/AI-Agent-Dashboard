import assert from "node:assert/strict";
import { test } from "node:test";
import {
  DUMMY_PASSWORD_HASH,
  generatePassword,
  hashPassword,
  passwordProblem,
  verifyPassword,
} from "./password.ts";

test("hashPassword produces a salted scrypt string", async () => {
  const a = await hashPassword("correct horse");
  const b = await hashPassword("correct horse");
  assert.match(a, /^scrypt\$32768\$8\$1\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+$/);
  assert.notEqual(a, b);
});

test("verifyPassword accepts the right password and rejects others", async () => {
  const hash = await hashPassword("correct horse");
  assert.equal(await verifyPassword("correct horse", hash), true);
  assert.equal(await verifyPassword("wrong horse", hash), false);
  assert.equal(await verifyPassword("x", "garbage"), false);
  assert.equal(await verifyPassword("x", DUMMY_PASSWORD_HASH), false);
});

test("passwordProblem enforces length bounds", () => {
  assert.equal(passwordProblem("1234567"), "Use at least 8 characters.");
  assert.equal(passwordProblem("12345678"), null);
  assert.equal(passwordProblem("a".repeat(128)), null);
  assert.equal(passwordProblem("a".repeat(129)), "Use at most 128 characters.");
});

test("generatePassword makes 16 unambiguous characters", () => {
  const pw = generatePassword();
  assert.equal(pw.length, 16);
  assert.match(pw, /^[^0O1lI]+$/);
  assert.equal(passwordProblem(pw), null);
});
