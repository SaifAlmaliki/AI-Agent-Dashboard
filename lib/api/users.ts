// Server-only: the user-management and setup-status endpoints of rca-api. Import from Server Components and Server Actions.
import { api, expectOk, type ApiAuth } from "./client.ts";
import type { Role } from "./roles.ts";

/** The message for an unknown user, also for an id that can't be one. */
export const MISSING_USER = "That user no longer exists.";

// The limits of CreateUserIn in rca-api (pinned by users.test.ts against openapi.json)
export const MAX_NAME_LENGTH = 200;
export const MAX_EMAIL_LENGTH = 254;

export const userIdProblem = (id: unknown): string | null => (typeof id === "string" && id ? null : MISSING_USER);

/** Input that rca-api would refuse with a bare "request isn't valid": say what is wrong instead. */
export function createUserProblem(input: { name: string; email: string }): string | null {
  if (input.name.length > MAX_NAME_LENGTH) return "Use a shorter name.";
  if (input.email.length > MAX_EMAIL_LENGTH) return "Enter a valid email address.";
  return null;
}

export const listUsers = (auth: ApiAuth) => api(auth, "get", "/v1/users");

export const createUser = (auth: ApiAuth, body: { name: string; email: string; role: Role; password: string }) =>
  api(auth, "post", "/v1/users", { body });

export const resetPassword = (auth: ApiAuth, id: string, password: string) =>
  api(auth, "post", "/v1/users/{id}/reset-password", { params: { id }, body: { password } });

export const setRole = (auth: ApiAuth, id: string, role: Role) =>
  api(auth, "patch", "/v1/users/{id}", { params: { id }, body: { role } });

export const disableUser = (auth: ApiAuth, id: string, intent: "disable" | "delete") =>
  api(auth, "post", "/v1/users/{id}/disable", { params: { id }, body: { intent } });

export const enableUser = (auth: ApiAuth, id: string) => api(auth, "post", "/v1/users/{id}/enable", { params: { id } });

export const deleteUserRow = (auth: ApiAuth, id: string) => api(auth, "delete", "/v1/users/{id}", { params: { id } });

export const generatedPassword = (auth: ApiAuth) => api(auth, "get", "/v1/users/generated-password");

/** Whether an active admin exists. Throws an ApiError when rca-api can't answer (wrap in `tryApi`/`nullOnApiError`). */
export async function getSetupStatus(): Promise<{ hasAdmin: boolean }> {
  return expectOk(await api(null, "get", "/v1/auth/setup-status"));
}
