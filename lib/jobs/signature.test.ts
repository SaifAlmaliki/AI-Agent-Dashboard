import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { verifyJobSignature } from "./signature.ts";

const vector = JSON.parse(readFileSync("services/rca-service/tests/fixtures/job_signature_vector.json", "utf8"));
const header = `t=${vector.t},v1=${vector.v1}`;
const at = (seconds: number) => (vector.t + seconds) * 1000;

test("accepts the shared vector", () => {
  assert.equal(verifyJobSignature(vector.body, header, vector.secret, at(0)), true);
  assert.equal(verifyJobSignature(vector.body, header, vector.secret, at(300)), true);
  assert.equal(verifyJobSignature(vector.body, header, vector.secret, at(-300)), true);
});

test("rejects skew > 300 s", () => {
  assert.equal(verifyJobSignature(vector.body, header, vector.secret, at(301)), false);
  assert.equal(verifyJobSignature(vector.body, header, vector.secret, at(-301)), false);
});

test("rejects tampered body", () => {
  assert.equal(verifyJobSignature(`${vector.body} `, header, vector.secret, at(0)), false);
  assert.equal(verifyJobSignature(vector.body.replace("runToken", "runTokeN"), header, vector.secret, at(0)), false);
});

test("rejects a tampered signature, time, or secret", () => {
  const flipped = vector.v1.replace(/.$/, vector.v1.endsWith("0") ? "1" : "0");
  assert.equal(verifyJobSignature(vector.body, `t=${vector.t},v1=${flipped}`, vector.secret, at(0)), false);
  assert.equal(verifyJobSignature(vector.body, `t=${vector.t + 1},v1=${vector.v1}`, vector.secret, at(0)), false);
  assert.equal(verifyJobSignature(vector.body, header, `${vector.secret}x`, at(0)), false);
});

test("rejects a missing or malformed header, and a missing or short secret", () => {
  for (const bad of [null, "", "garbage", `t=${vector.t}`, `v1=${vector.v1}`, `t=abc,v1=${vector.v1}`, `t=${vector.t},v1=`, `t=${vector.t},v1=${vector.v1.slice(2)}`]) {
    assert.equal(verifyJobSignature(vector.body, bad, vector.secret, at(0)), false, String(bad));
  }
  assert.equal(verifyJobSignature(vector.body, header, undefined, at(0)), false);
  assert.equal(verifyJobSignature(vector.body, header, "", at(0)), false);
  assert.equal(verifyJobSignature(vector.body, header, "REPLACE_ME", at(0)), false);
});
