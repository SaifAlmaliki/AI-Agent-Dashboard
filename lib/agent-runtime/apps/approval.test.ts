import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { before, test } from "node:test";
import { openApproval, sealApproval } from "./approval.ts";

const action = { id: "card-1", userId: "user-1", agentId: "agent-1", action: "GMAIL_SEND_EMAIL", args: { to: "a@b.c" } };

before(() => {
  process.env.AGENT_SECRETS_KEY = randomBytes(32).toString("base64");
});

test("sealApproval hands back the token and the moment the card stops working", () => {
  const started = Date.now();
  const { token, expiresAt } = sealApproval(action);
  const opened = openApproval(token, "user-1", "agent-1");
  assert.ok(opened);
  assert.equal(new Date(expiresAt).getTime(), (opened as { expiresAt?: number }).expiresAt);
  assert.match(expiresAt, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/);
  const lifetime = new Date(expiresAt).getTime() - started;
  assert.ok(lifetime >= 30 * 60 * 1000 && lifetime < 30 * 60 * 1000 + 5_000);
});

test("openApproval still refuses another user, another agent and a forged token", () => {
  const { token } = sealApproval(action);
  assert.equal(openApproval(token, "someone-else", "agent-1"), undefined);
  assert.equal(openApproval(token, "user-1", "another-agent"), undefined);
  const [version, iv, tag, ciphertext] = token.split(".");
  assert.equal(openApproval([version, iv, tag, "A".repeat(ciphertext.length)].join("."), "user-1", "agent-1"), undefined);
});
