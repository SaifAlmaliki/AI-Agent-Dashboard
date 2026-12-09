import { cache } from "react";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { ApiError, orFailure, type ApiAuth } from "@/lib/api/client";
import { fetchSession, type AuthUser } from "@/lib/api/auth";
import { signedInOrFailure } from "@/lib/api/route-session";
import { SESSION_COOKIE } from "@/lib/auth-constants";

export { SESSION_COOKIE };
export type { AuthUser };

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

/** The session cookie as the bearer for rca-api, or null when signed out. Deduped per request. */
export const getApiAuth = cache(async (): Promise<ApiAuth | null> => {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  return token ? { bearer: token } : null;
});

/** Current session, even if the user still has to change their password. Deduped per request. */
export const getSessionAllowingPasswordChange = cache(
  async (): Promise<{ user: AuthUser } | null> => {
    const auth = await getApiAuth();
    if (!auth) return null;
    const result = await fetchSession(auth);
    if (result.ok) return { user: result.data.user };
    if (result.status === 401) return null;
    throw new ApiError(result);
  },
);

/** Current session; null when signed out or a password change is still pending. */
export const getSession = cache(async (): Promise<{ user: AuthUser } | null> => {
  const session = await getSessionAllowingPasswordChange();
  if (!session || session.user.mustChangePassword) return null;
  return session;
});

/**
 * For route handlers: `getSession()`, or the ready JSON `Response` (rca-api's status, a readable `error`) when
 * rca-api can't answer. `if (session instanceof Response) return session;`, then handle `null` as signed out.
 */
export const sessionOrFailure = () => orFailure(getSession);

/**
 * The first line of a route handler that needs the signed-in user: `{ user, auth }` (the user and the bearer for rca-api),
 * or the ready JSON `Response` (401 signed out, 503 when rca-api can't answer). `if (session instanceof Response) return session;`
 */
export const routeSession = () =>
  signedInOrFailure(async () => {
    const [session, auth] = await Promise.all([getSession(), getApiAuth()]);
    return session && auth ? { user: session.user, auth } : null;
  });

/** Use in protected pages: returns the user or redirects. */
export async function requireUser(): Promise<AuthUser> {
  const session = await getSessionAllowingPasswordChange();
  if (!session) redirect("/sign-in");
  if (session.user.mustChangePassword) redirect("/change-password");
  return session.user;
}

/** Use in protected pages that call rca-api: the bearer, or a redirect like `requireUser`. */
export async function requireApiAuth(): Promise<ApiAuth> {
  await requireUser();
  const auth = await getApiAuth();
  if (!auth) redirect("/sign-in");
  return auth;
}

export async function requireAdmin(): Promise<AuthUser> {
  const user = await requireUser();
  if (!user.permissions.includes("users.manage")) notFound();
  return user;
}
