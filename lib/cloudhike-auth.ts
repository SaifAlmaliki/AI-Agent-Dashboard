// Server-only wrapper around the CloudHike.dev Auth HTTP API.
// Docs: https://cloudhike.dev/docs/auth

export type AuthUser = {
  id: string;
  email: string;
  name?: string | null;
  image?: string | null;
  emailVerified?: boolean;
};

export type AuthSession = {
  session: { token?: string; expiresAt?: string } | null;
  user: AuthUser;
};

export type SocialProvider = "google" | "github";

export class AuthError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

function authUrl() {
  const url = process.env.AUTH_URL;
  if (!url) throw new Error("AUTH_URL is not set");
  return url.replace(/\/$/, "");
}

function baseHeaders(): Record<string, string> {
  return {
    "content-type": "application/json",
    "x-api-key": process.env.AUTH_PUBLISHABLE_KEY ?? "",
  };
}

async function request<T>(path: string, init: RequestInit & { token?: string } = {}): Promise<T> {
  const { token, headers, ...rest } = init;
  const res = await fetch(`${authUrl()}${path}`, {
    ...rest,
    headers: {
      ...baseHeaders(),
      ...(token ? { authorization: `Bearer ${token}` } : {}),
      ...headers,
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new AuthError(body?.message ?? `Auth request failed (${res.status})`, res.status);
  }
  return res.json() as Promise<T>;
}

export function signUpEmail(name: string, email: string, password: string) {
  return request<{ token: string | null; user: AuthUser }>("/sign-up/email", {
    method: "POST",
    body: JSON.stringify({ name, email, password }),
  });
}

export function signInEmail(email: string, password: string) {
  return request<{ token: string; user: AuthUser }>("/sign-in/email", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

/** Returns the session for a token, or null if it is missing/expired/invalid. */
export async function getAuthSession(token: string): Promise<AuthSession | null> {
  try {
    const data = await request<AuthSession | null>("/get-session", { token });
    return data?.user ? data : null;
  } catch {
    return null;
  }
}

export async function signOutToken(token: string) {
  await request("/sign-out", { method: "POST", token, body: "{}" }).catch(() => {});
}

/**
 * Browser start link for Google/GitHub. CloudHike sends the user back to `returnTo`
 * with `#token=...` (or `#error=...`) in the URL fragment.
 */
export function socialSignInUrl(provider: SocialProvider, returnTo: string) {
  return `${authUrl()}/social/${provider}?to=${encodeURIComponent(returnTo)}`;
}
