"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import {
  AuthError,
  getAuthSession,
  signInEmail,
  signOutToken,
  signUpEmail,
} from "@/lib/cloudhike-auth";
import { clearSessionCookie, SESSION_COOKIE, setSessionCookie } from "@/lib/session";
import { syncUser } from "@/lib/users";

export type AuthFormState = { error?: string; message?: string; email?: string; name?: string };

function str(form: FormData, key: string) {
  return String(form.get(key) ?? "").trim();
}

function errorMessage(err: unknown, fallback: string) {
  if (err instanceof AuthError) {
    if (err.status === 403) return "Please verify your email before signing in. Check your inbox.";
    return err.message;
  }
  console.error(err);
  return fallback;
}

/** Validate a token with CloudHike, store it in an HTTP-only cookie and save the user. */
async function startSession(token: string) {
  const session = await getAuthSession(token);
  if (!session) throw new AuthError("Could not verify your session. Please try again.", 401);
  await syncUser(session.user);
  await setSessionCookie(token, session.session?.expiresAt);
}

export async function signInAction(_: AuthFormState, form: FormData): Promise<AuthFormState> {
  const email = str(form, "email");
  const password = String(form.get("password") ?? "");
  if (!email || !password) return { error: "Email and password are required.", email };

  try {
    const { token } = await signInEmail(email, password);
    await startSession(token);
  } catch (err) {
    return { error: errorMessage(err, "Sign in failed. Please try again."), email };
  }
  redirect("/dashboard");
}

export async function signUpAction(_: AuthFormState, form: FormData): Promise<AuthFormState> {
  const name = str(form, "name");
  const email = str(form, "email");
  const password = String(form.get("password") ?? "");
  if (!name || !email || !password) return { error: "All fields are required.", name, email };
  if (password.length < 8) return { error: "Password must be at least 8 characters.", name, email };

  try {
    const { token, user } = await signUpEmail(name, email, password);
    if (!token) {
      // Email verification is required: save the profile now, sign in after verifying.
      await syncUser(user);
      return { message: "Account created. Check your email to verify it, then sign in." };
    }
    await startSession(token);
  } catch (err) {
    return { error: errorMessage(err, "Sign up failed. Please try again."), name, email };
  }
  redirect("/dashboard");
}

/** Called by /auth/callback with the token CloudHike put in the URL fragment. */
export async function completeSocialSignIn(token: string): Promise<{ error: string }> {
  try {
    await startSession(token);
  } catch (err) {
    return { error: errorMessage(err, "Social sign in failed. Please try again.") };
  }
  redirect("/dashboard");
}

export async function signOutAction() {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (token) await signOutToken(token);
  await clearSessionCookie();
  redirect("/sign-in");
}
