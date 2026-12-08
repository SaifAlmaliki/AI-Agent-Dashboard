"use server";

import { revalidatePath } from "next/cache";
import { ApiError, userMessage, type ApiResult } from "@/lib/api/client";
import type { Role } from "@/lib/api/roles";
import {
  createUser,
  disableUser,
  enableUser,
  generatedPassword,
  resetPassword,
  setRole,
} from "@/lib/api/users";
import { deleteUser } from "@/lib/auth/delete-user";
import { requireAdmin, requireApiAuth } from "@/lib/session";

export type UserActionResult =
  | { ok: true; warnings?: string[]; password?: string }
  | { ok: false; error: string };

const PATH = "/dashboard/settings/users";
const GENERIC_ERROR = "Something went wrong. Try again.";

const adminAuth = async () => {
  await requireAdmin();
  return requireApiAuth();
};

const text = (value: unknown) => (typeof value === "string" ? value : "");

function fail(err: unknown): UserActionResult {
  if (err instanceof ApiError) return { ok: false, error: userMessage(err) };
  console.error("User management action failed", { name: err instanceof Error ? err.name : typeof err });
  return { ok: false, error: GENERIC_ERROR };
}

/** The result for an rca-api answer: the failure's message, or `ok` (plus what the caller adds) after revalidating. */
function done(result: ApiResult<unknown>, extra?: { password?: string }): UserActionResult {
  if (!result.ok) return fail(new ApiError(result));
  revalidatePath(PATH);
  return { ok: true, ...extra };
}

/** A fresh password for the form, or null when rca-api can't make one right now. */
export async function generatePasswordAction(): Promise<string | null> {
  const result = await generatedPassword(await adminAuth());
  return result.ok ? result.data.password : null;
}

export async function addUserAction(input: {
  name: string;
  email: string;
  role: Role;
  password: string;
}): Promise<UserActionResult> {
  const auth = await adminAuth();
  const password = text(input?.password);
  const result = await createUser(auth, {
    name: text(input?.name),
    email: text(input?.email),
    role: input?.role,
    password,
  });
  return done(result, { password });
}

export async function resetPasswordAction(userId: string, password: string): Promise<UserActionResult> {
  const auth = await adminAuth();
  const next = text(password);
  return done(await resetPassword(auth, text(userId), next), { password: next });
}

export async function setRoleAction(userId: string, role: Role): Promise<UserActionResult> {
  const auth = await adminAuth();
  return done(await setRole(auth, text(userId), role));
}

export async function setDisabledAction(userId: string, disabled: boolean): Promise<UserActionResult> {
  const auth = await adminAuth();
  if (typeof disabled !== "boolean") return { ok: false, error: GENERIC_ERROR };
  return done(disabled ? await disableUser(auth, text(userId), "disable") : await enableUser(auth, text(userId)));
}

export async function deleteUserAction(userId: string): Promise<UserActionResult> {
  const auth = await adminAuth();
  try {
    const { warnings } = await deleteUser(auth, text(userId));
    revalidatePath(PATH);
    return { ok: true, warnings };
  } catch (err) {
    return fail(err);
  }
}
