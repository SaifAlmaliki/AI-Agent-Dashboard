import assert from "node:assert/strict";
import { test } from "node:test";
import { guardAction } from "./action.ts";
import { ApiError } from "./client.ts";
import { UNREACHABLE_MESSAGE } from "./messages.ts";

const asError = (message: string) => ({ error: message });

test("an action that works returns what it returned", async () => {
  assert.deepEqual(await guardAction<{ id?: string; error?: string }>(async () => ({ id: "a1" }), asError), { id: "a1" });
});

test("rca-api being down is the unreachable message, never a throw", async () => {
  const result = await guardAction(async () => {
    throw new ApiError({ ok: false, status: 503, code: "unreachable", detail: "The service isn't reachable." });
  }, asError);
  assert.deepEqual(result, { error: UNREACHABLE_MESSAGE });
});

test("another rca-api refusal shows its own message", async () => {
  const result = await guardAction(async () => {
    throw new ApiError({ ok: false, status: 403, code: "forbidden", detail: "You don't have access to this." });
  }, asError);
  assert.deepEqual(result, { error: "You don't have access to this." });
});

test("a redirect (or any other error) still passes through", async () => {
  const redirect = Object.assign(new Error("NEXT_REDIRECT"), { digest: "NEXT_REDIRECT;replace;/sign-in;307;" });
  await assert.rejects(
    guardAction(async () => {
      throw redirect;
    }, asError),
    (error) => error === redirect,
  );
});
