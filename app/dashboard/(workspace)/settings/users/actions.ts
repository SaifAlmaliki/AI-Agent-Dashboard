"use server";

import { eq } from "drizzle-orm";
import { revalidatePath } from "next/cache";
import { db, users } from "@/db";
import { deleteUser } from "@/lib/auth/delete-user";
import { generatePassword, hashPassword, passwordProblem } from "@/lib/auth/password";
import { checkUserChange, type Role, type UserChange } from "@/lib/auth/policy";
import { revokeUserSessions } from "@/lib/auth/sessions";
import { countActiveAdmins, createUser, UserInputError } from "@/lib/auth/users";
import { requireAdmin } from "@/lib/session";

export type UserActionResult =
  | { ok: true; warnings?: string[]; password?: string }
  | { ok: false; error: string };

const PATH = "/dashboard/settings/users";
const GENERIC_ERROR = "Something went wrong. Try again.";
const MISSING_USER = "That user no longer exists.";

const isRole = (value: unknown): value is Role => value === "admin" || value === "member";

function fail(err: unknown): UserActionResult {
  if (err instanceof UserInputError) return { ok: false, error: err.message };
  console.error("User management action failed", { name: err instanceof Error ? err.name : typeof err });
  return { ok: false, error: GENERIC_ERROR };
}

/** Loads the target and applies the self-protection and last-admin rules. */
async function loadTarget(
  actorId: string,
  userId: unknown,
  change: UserChange,
): Promise<{ ok: true; target: { id: string; name: string; role: Role; disabled: boolean } } | { ok: false; error: string }> {
  if (typeof userId !== "string" || !userId) return { ok: false, error: MISSING_USER };
  const [row] = await db
    .select({ id: users.id, name: users.name, role: users.role, disabledAt: users.disabledAt })
    .from(users)
    .where(eq(users.id, userId))
    .limit(1);
  if (!row) return { ok: false, error: MISSING_USER };
  const target = { id: row.id, name: row.name, role: row.role, disabled: row.disabledAt !== null };
  const refusal = checkUserChange({ actorId, target, change, activeAdminCount: await countActiveAdmins() });
  if (refusal) return { ok: false, error: refusal };
  return { ok: true, target };
}

export async function generatePasswordAction(): Promise<string> {
  await requireAdmin();
  return generatePassword();
}

export async function addUserAction(input: {
  name: string;
  email: string;
  role: Role;
  password: string;
}): Promise<UserActionResult> {
  await requireAdmin();
  try {
    const name = typeof input?.name === "string" ? input.name.trim() : "";
    const email = typeof input?.email === "string" ? input.email.trim() : "";
    const password = typeof input?.password === "string" ? input.password : "";
    if (!name) return { ok: false, error: "Enter a name." };
    if (!email.includes("@")) return { ok: false, error: "Enter a valid email address." };
    if (!isRole(input.role)) return { ok: false, error: GENERIC_ERROR };
    const problem = passwordProblem(password);
    if (problem) return { ok: false, error: problem };
    await createUser({ name, email, password, role: input.role, mustChangePassword: true });
    revalidatePath(PATH);
    return { ok: true, password };
  } catch (err) {
    return fail(err);
  }
}

export async function resetPasswordAction(userId: string, password: string): Promise<UserActionResult> {
  const admin = await requireAdmin();
  try {
    const problem = passwordProblem(typeof password === "string" ? password : "");
    if (problem) return { ok: false, error: problem };
    const loaded = await loadTarget(admin.id, userId, "reset-password");
    if (!loaded.ok) return loaded;
    await db
      .update(users)
      .set({ passwordHash: await hashPassword(password), mustChangePassword: true, failedSignIns: 0, lockedUntil: null, updatedAt: new Date() })
      .where(eq(users.id, loaded.target.id));
    await revokeUserSessions(loaded.target.id);
    revalidatePath(PATH);
    return { ok: true, password };
  } catch (err) {
    return fail(err);
  }
}

export async function setRoleAction(userId: string, role: Role): Promise<UserActionResult> {
  const admin = await requireAdmin();
  try {
    if (!isRole(role)) return { ok: false, error: GENERIC_ERROR };
    const loaded = await loadTarget(admin.id, userId, role === "admin" ? "promote" : "demote");
    if (!loaded.ok) return loaded;
    if (loaded.target.role === role) return { ok: true };
    await db.update(users).set({ role, updatedAt: new Date() }).where(eq(users.id, loaded.target.id));
    await revokeUserSessions(loaded.target.id);
    revalidatePath(PATH);
    return { ok: true };
  } catch (err) {
    return fail(err);
  }
}

export async function setDisabledAction(userId: string, disabled: boolean): Promise<UserActionResult> {
  const admin = await requireAdmin();
  try {
    if (typeof disabled !== "boolean") return { ok: false, error: GENERIC_ERROR };
    const loaded = await loadTarget(admin.id, userId, disabled ? "disable" : "enable");
    if (!loaded.ok) return loaded;
    await db
      .update(users)
      .set({ disabledAt: disabled ? new Date() : null, updatedAt: new Date() })
      .where(eq(users.id, loaded.target.id));
    if (disabled) await revokeUserSessions(loaded.target.id);
    revalidatePath(PATH);
    return { ok: true };
  } catch (err) {
    return fail(err);
  }
}

export async function deleteUserAction(userId: string): Promise<UserActionResult> {
  const admin = await requireAdmin();
  try {
    const loaded = await loadTarget(admin.id, userId, "delete");
    if (!loaded.ok) return loaded;
    const { warnings } = await deleteUser(loaded.target.id);
    revalidatePath(PATH);
    return { ok: true, warnings };
  } catch (err) {
    return fail(err);
  }
}
