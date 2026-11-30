import { cache } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAuthSession } from "@/lib/cloudhike-auth";
import { SESSION_COOKIE } from "@/lib/auth-constants";

export { SESSION_COOKIE };
const DEFAULT_MAX_AGE = 60 * 60 * 24 * 7; // 7 days

/** Call from Server Actions / Route Handlers only. */
export async function setSessionCookie(token: string, expiresAt?: string) {
  const store = await cookies();
  const expires = expiresAt ? new Date(expiresAt) : undefined;
  store.set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    ...(expires && !Number.isNaN(expires.getTime()) ? { expires } : { maxAge: DEFAULT_MAX_AGE }),
  });
}

export async function clearSessionCookie() {
  (await cookies()).delete(SESSION_COOKIE);
}

/** Current CloudHike session (validated server-side), deduped per request. */
export const getSession = cache(async () => {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return null;
  return getAuthSession(token);
});

/** Use in protected pages: returns the user or redirects to /sign-in. */
export async function requireUser() {
  const session = await getSession();
  if (!session) redirect("/sign-in");
  return session.user;
}
