import assert from "node:assert/strict";
import { test } from "node:test";
import {
  afterFailedSignIn,
  checkUserChange,
  isLocked,
  normalizeEmail,
  type Role,
  type UserChange,
} from "./policy.ts";

const now = new Date("2026-12-04T12:00:00Z");

test("normalizeEmail trims and lowercases", () => {
  assert.equal(normalizeEmail("  Ada@Acme.COM "), "ada@acme.com");
});

test("afterFailedSignIn counts up then locks at the fifth failure", () => {
  assert.deepEqual(afterFailedSignIn(3, now), {
    failedSignIns: 4,
    lockedUntil: null,
  });
  assert.deepEqual(afterFailedSignIn(4, now), {
    failedSignIns: 0,
    lockedUntil: new Date(now.getTime() + 15 * 60_000),
  });
});

test("isLocked is true only while lockedUntil is in the future", () => {
  assert.equal(isLocked(new Date(now.getTime() + 1), now), true);
  assert.equal(isLocked(now, now), false);
  assert.equal(isLocked(null, now), false);
});

function change(
  change: UserChange,
  opts: {
    actorId?: string;
    role?: Role;
    disabled?: boolean;
    activeAdminCount: number;
  },
) {
  return checkUserChange({
    actorId: opts.actorId ?? "actor",
    target: {
      id: "target",
      role: opts.role ?? "admin",
      disabled: opts.disabled ?? false,
    },
    change,
    activeAdminCount: opts.activeAdminCount,
  });
}

test("checkUserChange stops admins changing themselves", () => {
  for (const c of ["demote", "disable", "delete"] as const) {
    assert.equal(typeof change(c, { actorId: "target", activeAdminCount: 3 }), "string");
  }
});

test("checkUserChange keeps at least one active admin", () => {
  for (const c of ["demote", "disable", "delete"] as const) {
    assert.equal(typeof change(c, { activeAdminCount: 1 }), "string");
    assert.equal(change(c, { activeAdminCount: 2 }), null);
  }
});

test("checkUserChange allows harmless changes", () => {
  assert.equal(
    change("reset-password", { actorId: "target", activeAdminCount: 1 }),
    null,
  );
  assert.equal(change("promote", { role: "member", activeAdminCount: 1 }), null);
  assert.equal(change("enable", { disabled: true, activeAdminCount: 1 }), null);
  assert.equal(change("disable", { role: "member", activeAdminCount: 1 }), null);
});
