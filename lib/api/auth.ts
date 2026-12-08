// Server-only: the auth endpoints of rca-api. Import from Server Components, Server Actions and route handlers.
import { api, type ApiAuth, type ApiResult } from "./client.ts";
import type { components } from "./types.ts";

export type AuthUser = components["schemas"]["UserOut"] & { permissions: string[] };

export const signIn = (email: string, password: string) =>
  api(null, "post", "/v1/auth/sign-in", { body: { email, password } });

export const signOut = (auth: ApiAuth) => api(auth, "post", "/v1/auth/sign-out");

export async function fetchSession(auth: ApiAuth): Promise<ApiResult<{ user: AuthUser; expiresAt: string }>> {
  const result = await api(auth, "get", "/v1/auth/session");
  if (!result.ok) return result;
  const { user, permissions, expiresAt } = result.data;
  return { ok: true, data: { user: { ...user, permissions }, expiresAt } };
}

export const changePassword = (auth: ApiAuth, current: string, next: string) =>
  api(auth, "post", "/v1/auth/change-password", { body: { current, next } });
