export type Role = "admin" | "member";

export type UserChange =
  | "demote"
  | "disable"
  | "delete"
  | "promote"
  | "enable"
  | "reset-password";

export const MAX_FAILED_SIGN_INS = 5;
export const LOCK_MS = 15 * 60_000;

export function normalizeEmail(raw: string): string {
  return raw.trim().toLowerCase();
}

export function afterFailedSignIn(
  failed: number,
  now: Date,
): { failedSignIns: number; lockedUntil: Date | null } {
  const next = failed + 1;
  if (next >= MAX_FAILED_SIGN_INS) {
    return { failedSignIns: 0, lockedUntil: new Date(now.getTime() + LOCK_MS) };
  }
  return { failedSignIns: next, lockedUntil: null };
}

export function isLocked(lockedUntil: Date | null, now: Date): boolean {
  return lockedUntil !== null && lockedUntil.getTime() > now.getTime();
}

/** Returns a user-facing refusal, or null when the change is allowed. */
export function checkUserChange(input: {
  actorId: string;
  target: { id: string; role: Role; disabled: boolean };
  change: UserChange;
  activeAdminCount: number;
}): string | null {
  const { actorId, target, change, activeAdminCount } = input;
  if (change !== "demote" && change !== "disable" && change !== "delete") {
    return null;
  }
  if (actorId === target.id) {
    if (change === "demote") return "You can't remove your own admin access.";
    if (change === "disable") return "You can't disable your own account.";
    return "You can't delete your own account.";
  }
  if (target.role === "admin" && !target.disabled && activeAdminCount <= 1) {
    return "There must be at least one active admin.";
  }
  return null;
}
