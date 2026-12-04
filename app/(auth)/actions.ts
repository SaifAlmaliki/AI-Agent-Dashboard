"use server";

import { eq, sql } from "drizzle-orm";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { db, users } from "@/db";
import { DUMMY_PASSWORD_HASH, verifyPassword } from "@/lib/auth/password";
import { isLocked, LOCK_MS, MAX_FAILED_SIGN_INS } from "@/lib/auth/policy";
import { createSession, deleteSession } from "@/lib/auth/sessions";
import { findUserByEmail } from "@/lib/auth/users";
import { clearSessionCookie, SESSION_COOKIE, setSessionCookie } from "@/lib/session";

export type AuthFormState = { error?: string; message?: string; email?: string };

const BAD_CREDENTIALS = "Email or password is incorrect.";
const LOCKED = "Too many attempts. Try again in a few minutes.";

export async function signInAction(_: AuthFormState, form: FormData): Promise<AuthFormState> {
  const email = String(form.get("email") ?? "").trim();
  const password = String(form.get("password") ?? "");
  if (!email || !password) return { error: "Email and password are required.", email };

  const user = await findUserByEmail(email);
  if (!user) {
    await verifyPassword(password, DUMMY_PASSWORD_HASH);
    return { error: BAD_CREDENTIALS, email };
  }

  const now = new Date();
  if (isLocked(user.lockedUntil, now)) return { error: LOCKED, email };

  const valid = await verifyPassword(password, user.passwordHash);
  if (!valid) {
    // Counted in SQL so parallel guesses can't all write the same stale count.
    await db
      .update(users)
      .set({
        failedSignIns: sql`CASE WHEN ${users.failedSignIns} + 1 >= ${MAX_FAILED_SIGN_INS} THEN 0 ELSE ${users.failedSignIns} + 1 END`,
        lockedUntil: sql`CASE WHEN ${users.failedSignIns} + 1 >= ${MAX_FAILED_SIGN_INS} THEN now() + (${LOCK_MS}::double precision * interval '1 millisecond') ELSE ${users.lockedUntil} END`,
      })
      .where(eq(users.id, user.id));
    return { error: BAD_CREDENTIALS, email };
  }
  if (user.disabledAt) return { error: BAD_CREDENTIALS, email };

  await db
    .update(users)
    .set({ failedSignIns: 0, lockedUntil: null, lastSignInAt: now })
    .where(eq(users.id, user.id));
  const { token, expiresAt } = await createSession(user.id);
  await setSessionCookie(token, expiresAt);
  redirect(user.mustChangePassword ? "/change-password" : "/dashboard");
}

export async function signOutAction() {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (token) await deleteSession(token);
  await clearSessionCookie();
  redirect("/sign-in");
}
