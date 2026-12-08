"use server";

import { redirect } from "next/navigation";
import { userMessage } from "@/lib/api/client";
import { changePassword } from "@/lib/api/auth";
import { getApiAuth, getSessionAllowingPasswordChange } from "@/lib/session";

export type ChangePasswordState = { error?: string; message?: string };

export async function changePasswordAction(
  _: ChangePasswordState,
  form: FormData,
): Promise<ChangePasswordState> {
  const session = await getSessionAllowingPasswordChange();
  const auth = await getApiAuth();
  if (!session || !auth) redirect("/sign-in");

  const current = String(form.get("current") ?? "");
  const next = String(form.get("next") ?? "");
  const confirm = String(form.get("confirm") ?? "");
  const from = form.get("from") === "forced" ? "forced" : "settings";

  if (next !== confirm) return { error: "The new passwords don't match." };

  const result = await changePassword(auth, current, next);
  if (!result.ok) {
    if (result.status === 401) redirect("/sign-in");
    return { error: userMessage(result) };
  }

  if (from === "forced") redirect("/dashboard");
  return { message: "Password changed. You're signed out everywhere else." };
}