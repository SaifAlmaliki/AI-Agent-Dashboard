"use server";

import { redirect } from "next/navigation";
import { userMessage } from "@/lib/api/client";
import { signIn, signOut } from "@/lib/api/auth";
import { clearSessionCookie, getApiAuth, setSessionCookie } from "@/lib/session";

export type AuthFormState = { error?: string; message?: string; email?: string };

export async function signInAction(_: AuthFormState, form: FormData): Promise<AuthFormState> {
  const email = String(form.get("email") ?? "").trim();
  const password = String(form.get("password") ?? "");
  if (!email || !password) return { error: "Email and password are required.", email };

  const result = await signIn(email, password);
  if (!result.ok) return { error: userMessage(result), email };

  await setSessionCookie(result.data.token, new Date(result.data.expiresAt));
  redirect(result.data.mustChangePassword ? "/change-password" : "/dashboard");
}

export async function signOutAction() {
  const auth = await getApiAuth();
  // Fails open: if rca-api can't be reached the cookie is still cleared, so this browser is signed out
  // and the server-side session simply expires on its own.
  if (auth) await signOut(auth);
  await clearSessionCookie();
  redirect("/sign-in");
}
