// Server-only: the dashboard endpoints of rca-api. Import from Server Components, Server Actions and route handlers.
import { api, userMessage, type ApiAuth, type ApiFailure, type ApiResult } from "./client.ts";
import type { components } from "./types.ts";

export type DashboardInput = components["schemas"]["CreateDashboardIn"];
export type DashboardAppearanceBody = components["schemas"]["SetAppearanceIn"]["appearance"];

export const INVALID_APPEARANCE_MESSAGE = "Some of those settings aren't valid.";
export const COULD_NOT_CREATE = "Could not create your dashboard. Please try again.";

/** The user's dashboards, oldest first. */
export const listDashboards = (auth: ApiAuth) => api(auth, "get", "/v1/dashboards");

export const createDashboard = (auth: ApiAuth, input: DashboardInput) => api(auth, "post", "/v1/dashboards", { body: input });

/** What a form shows for a failed create: the name messages (400), the retry text (503), otherwise one fixed sentence. */
export const createFailureMessage = (failure: Pick<ApiFailure, "status" | "detail">) =>
  failure.status === 400 || failure.status === 503 ? userMessage(failure) : COULD_NOT_CREATE;

/** `{ appearance }` out of a request body, or null when the body isn't an object with that key. rca-api checks what's inside. */
export function appearanceFromBody(raw: unknown): { appearance: DashboardAppearanceBody } | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return null;
  const { appearance } = raw as { appearance?: unknown };
  return appearance === undefined ? null : { appearance: appearance as DashboardAppearanceBody };
}

/** `null` goes back to the default look. rca-api's 422 (an appearance that isn't valid) is today's 400 message. */
export async function setDashboardAppearance(
  auth: ApiAuth,
  id: string,
  appearance: DashboardAppearanceBody,
): Promise<ApiResult<undefined>> {
  const result = await api(auth, "patch", "/v1/dashboards/{id}/appearance", { params: { id }, body: { appearance } });
  if (result.ok || result.status !== 422) return result;
  return { ...result, status: 400, detail: INVALID_APPEARANCE_MESSAGE };
}
