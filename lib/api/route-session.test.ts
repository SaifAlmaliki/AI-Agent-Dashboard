import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError } from "./client.ts";
import { SIGNED_OUT_MESSAGE } from "./messages.ts";
import { signedInOrFailure } from "./route-session.ts";

const signedIn = { user: { id: "u1" }, auth: { bearer: "t" } };

test("a signed-in request gives the user and the bearer", async () => {
  assert.deepEqual(await signedInOrFailure(async () => signedIn), signedIn);
});

test("a signed-out request is the shared 401 response", async () => {
  const response = await signedInOrFailure(async () => null);
  assert.ok(response instanceof Response);
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGNED_OUT_MESSAGE });
  assert.equal(SIGNED_OUT_MESSAGE, "Please sign in again.");
});

test("rca-api being down is its status with a readable error, never a throw", async () => {
  const down = await signedInOrFailure(async () => {
    throw new ApiError({ ok: false, status: 503, code: "unreachable", detail: "The service isn't reachable." });
  });
  assert.ok(down instanceof Response);
  assert.equal(down.status, 503);
  assert.deepEqual(await down.json(), { error: "The service isn't reachable. Try again." });
  assert.equal(down.headers.get("Cache-Control"), "no-store");
});

test("other errors are not swallowed", async () => {
  await assert.rejects(
    signedInOrFailure(async () => {
      throw new TypeError("bug");
    }),
    TypeError,
  );
});
