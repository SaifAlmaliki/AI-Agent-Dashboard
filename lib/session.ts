import { cache } from "react";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { SESSION_COOKIE } from "@/lib/auth-constants";
import { findSession } from "@/lib/auth/sessions";
import { toAuthUser, type AuthUser } from "@/lib/auth/users";

export { SESSION_COOKIE };

/** Call from Server Actions / Route Handlers only. */
export async function setSessionCookie(token: string, expiresAt: Date) {
  const store = await cookies();
  store.set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    expires: expiresAt,
  });
}

export async function clearSessionCookie() {
  (await cookies()).delete(SESSION_COOKIE);
}

/** Current session, even if the user still has to change their password. Deduped per request. */
export const getSessionAllowingPasswordChange = cache(
  async (): Promise<{ user: AuthUser } | null> => {
    const token = (await cookies()).get(SESSION_COOKIE)?.value;
    if (!token) return null;
    const found = await findSession(token);
    if (!found) return null;
    return { user: toAuthUser(found.user) };
  },
);

/** Current session; null when signed out or a password change is still pending. */
export const getSession = cache(async (): Promise<{ user: AuthUser } | null> => {
  const session = await getSessionAllowingPasswordChange();
  if (!session || session.user.mustChangePassword) return null;
  return session;
});

/** Use in protected pages: returns the user or redirects. */
export async function requireUser(): Promise<AuthUser> {
  const session = await getSessionAllowingPasswordChange();
  if (!session) redirect("/sign-in");
  if (session.user.mustChangePassword) redirect("/change-password");
  return session.user;
}

export async function requireAdmin(): Promise<AuthUser> {
  const user = await requireUser();
  if (user.role !== "admin") notFound();
  return user;
}
