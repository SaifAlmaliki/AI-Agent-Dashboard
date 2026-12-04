"use server";

import { eq } from "drizzle-orm";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { db, users } from "@/db";
import { hashPassword, passwordProblem, verifyPassword } from "@/lib/auth/password";
import { revokeUserSessions } from "@/lib/auth/sessions";
import { getSessionAllowingPasswordChange, SESSION_COOKIE } from "@/lib/session";

export type ChangePasswordState = { error?: string; message?: string };

export async function changePasswordAction(
  _: ChangePasswordState,
  form: FormData,
): Promise<ChangePasswordState> {
  const session = await getSessionAllowingPasswordChange();
  if (!session) redirect("/sign-in");
  const { user } = session;

  const current = String(form.get("current") ?? "");
  const next = String(form.get("next") ?? "");
  const confirm = String(form.get("confirm") ?? "");
  const from = form.get("from") === "forced" ? "forced" : "settings";

  const [row] = await db
    .select({ passwordHash: users.passwordHash })
    .from(users)
    .where(eq(users.id, user.id))
    .limit(1);
  if (!row || !(await verifyPassword(current, row.passwordHash))) {
    return { error: "Your current password is incorrect." };
  }

  const problem = passwordProblem(next);
  if (problem) return { error: problem };
  if (next !== confirm) return { error: "The new passwords don't match." };
  if (next === current) return { error: "Choose a password you haven't used here." };

  await db
    .update(users)
    .set({
      passwordHash: await hashPassword(next),
      mustChangePassword: false,
      updatedAt: new Date(),
    })
    .where(eq(users.id, user.id));

  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  await revokeUserSessions(user.id, token);

  if (from === "forced") redirect("/dashboard");
  return { message: "Password changed. You're signed out everywhere else." };
}
