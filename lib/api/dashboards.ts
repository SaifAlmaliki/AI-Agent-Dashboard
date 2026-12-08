// Server-only: the dashboard endpoints of rca-api. Import from Server Components, Server Actions and route handlers.
import { api, type ApiAuth } from "./client.ts";
import type { components } from "./types.ts";

export type DashboardInput = components["schemas"]["CreateDashboardIn"];
export type DashboardAppearanceBody = components["schemas"]["SetAppearanceIn"]["appearance"];

/** The user's dashboards, oldest first. */
export const listDashboards = (auth: ApiAuth) => api(auth, "get", "/v1/dashboards");

export const createDashboard = (auth: ApiAuth, input: DashboardInput) => api(auth, "post", "/v1/dashboards", { body: input });

/** `null` goes back to the default look. */
export const setDashboardAppearance = (auth: ApiAuth, id: string, appearance: DashboardAppearanceBody) =>
  api(auth, "patch", "/v1/dashboards/{id}/appearance", { params: { id }, body: { appearance } });
