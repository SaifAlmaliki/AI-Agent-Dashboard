import assert from "node:assert/strict";
import { test } from "node:test";
import { maskSecrets } from "./mask.ts";

test("Composio keys are masked, also behind an underscore", () => {
  assert.equal(maskSecrets("bad key ak_AbC123-x was refused"), "bad key [key] was refused");
  assert.equal(maskSecrets("key=ck_live_9f8e7d"), "key=[key]");
  assert.equal(maskSecrets("header x_ak_AbC123 sent"), "header x_[key] sent");
});

test("a word that merely ends in ak or ck is left alone", () => {
  assert.equal(maskSecrets("rollback_failed, weak_ref"), "rollback_failed, weak_ref");
});

test("Bearer tokens are masked whatever they look like", () => {
  assert.equal(maskSecrets("Authorization: Bearer abc.def-ghi_jkl rejected"), "Authorization: Bearer [token] rejected");
  assert.equal(maskSecrets("bearer   XyZ"), "bearer [token]");
});

test("credentials in a URL are masked", () => {
  assert.equal(
    maskSecrets("GET https://user:p%40ss@backend.composio.dev/api failed"),
    "GET https://[credentials]@backend.composio.dev/api failed",
  );
  assert.equal(maskSecrets("see https://example.com/a@b"), "see https://example.com/a@b");
});

test("OpenRouter keys and other long tokens are masked", () => {
  assert.equal(maskSecrets("401 for sk-or-v1-0123456789abcdef0123456789abcdef"), "401 for [key]");
  assert.equal(maskSecrets("token 0123456789abcdefghijklmnopqrstuvwxyz rejected"), "token [token] rejected");
});

test("ordinary text passes through unchanged", () => {
  const plain = "Request failed with status 502 while listing connected accounts for toolkit gmail";
  assert.equal(maskSecrets(plain), plain);
});
