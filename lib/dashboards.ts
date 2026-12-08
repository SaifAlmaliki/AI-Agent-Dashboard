import { cookies } from "next/headers";
import { cache } from "react";
import { expectOk, type ApiAuth } from "@/lib/api/client";
import { listDashboards } from "@/lib/api/dashboards";

/** Cookie holding the id of the dashboard the user last selected in the sidebar picker. */
export const ACTIVE_DASHBOARD_COOKIE = "active_dashboard";

/** All of the user's dashboards, oldest first. Deduped per request (`auth` is the request's `getApiAuth()`/`requireApiAuth()`). Throws an ApiError when rca-api can't answer. */
export const getUserDashboards = cache(async (auth: ApiAuth) => expectOk(await listDashboards(auth)));

/** The user's first (primary) dashboard, or undefined if they haven't created one. */
export const getUserDashboard = cache(async (auth: ApiAuth) => (await getUserDashboards(auth))[0]);

/** The selected dashboard (from the cookie), falling back to the first one. */
export const getActiveDashboard = cache(async (auth: ApiAuth) => {
  const list = await getUserDashboards(auth);
  const selected = (await cookies()).get(ACTIVE_DASHBOARD_COOKIE)?.value;
  return list.find((d) => d.id === selected) ?? list[0];
});

/** Remember the selected dashboard. Call from Server Actions only. */
export async function setActiveDashboardCookie(dashboardId: string) {
  (await cookies()).set(ACTIVE_DASHBOARD_COOKIE, dashboardId, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 24 * 365,
  });
}
