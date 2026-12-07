import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { mintRcaToken } from "./token.ts";

const vector = JSON.parse(readFileSync("services/rca-service/tests/fixtures/jwt_vector.json", "utf8"));
const user = { id: vector.payload.sub, name: vector.payload.name, role: vector.payload.role };

function decodePayload(token: string) {
  return JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString("utf8"));
}

test("mintRcaToken matches the shared JWT vector byte for byte", () => {
  assert.equal(mintRcaToken(user, vector.payload.iat * 1000, vector.secret), vector.token);
});

test("mintRcaToken expires 60 seconds after it was issued", () => {
  const payload = decodePayload(mintRcaToken(user, 1_795_000_000_999, vector.secret));
  assert.equal(payload.iat, 1_795_000_000);
  assert.equal(payload.exp - payload.iat, 60);
  assert.equal(payload.iss, "blyzk");
  assert.equal(payload.aud, "rca-api");
});

test("mintRcaToken refuses a missing or short secret", () => {
  assert.throws(() => mintRcaToken(user, 0, ""), /RCA_SHARED_SECRET/);
  assert.throws(() => mintRcaToken(user, 0, "too-short"), /RCA_SHARED_SECRET/);
});
