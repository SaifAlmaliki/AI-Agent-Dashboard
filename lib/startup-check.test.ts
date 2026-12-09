import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { test } from "node:test";
import { hasSecretsKey, SecretsKeyError } from "./agent-runtime/secrets.ts";
import { sealApproval } from "./agent-runtime/apps/approval.ts";
import { configWarnings } from "./startup-check.ts";

const goodKey = () => randomBytes(32).toString("base64");

test("hasSecretsKey accepts only 32 bytes of base64", () => {
  assert.equal(hasSecretsKey(goodKey()), true);
  assert.equal(hasSecretsKey(""), false);
  assert.equal(hasSecretsKey(undefined), false);
  assert.equal(hasSecretsKey(randomBytes(16).toString("base64")), false);
});

test("connected apps without a valid AGENT_SECRETS_KEY warn that approvals won't work", () => {
  for (const AGENT_SECRETS_KEY of [undefined, "", "not-a-key", randomBytes(16).toString("base64")]) {
    const warnings = configWarnings({ COMPOSIO_API_KEY: "ak_example", AGENT_SECRETS_KEY });
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /AGENT_SECRETS_KEY/);
    assert.match(warnings[0], /approval/i);
  }
});

test("no warning when the key is valid, or when connected apps are off", () => {
  assert.deepEqual(configWarnings({ COMPOSIO_API_KEY: "ak_example", AGENT_SECRETS_KEY: goodKey() }), []);
  assert.deepEqual(configWarnings({ AGENT_SECRETS_KEY: "" }), []);
  assert.deepEqual(configWarnings({ COMPOSIO_API_KEY: "", AGENT_SECRETS_KEY: "" }), []);
});

test("sealing an approval without the key fails with SecretsKeyError, which the apps tool answers in plain words", () => {
  const saved = process.env.AGENT_SECRETS_KEY;
  process.env.AGENT_SECRETS_KEY = "";
  try {
    assert.throws(
      () => sealApproval({ id: "c", userId: "u", agentId: "a", action: "GMAIL_SEND_EMAIL", args: {} }),
      SecretsKeyError,
    );
  } finally {
    if (saved === undefined) delete process.env.AGENT_SECRETS_KEY;
    else process.env.AGENT_SECRETS_KEY = saved;
  }
});
