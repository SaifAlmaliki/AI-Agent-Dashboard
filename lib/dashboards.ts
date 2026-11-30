import { asc, eq } from "drizzle-orm";
import { cookies } from "next/headers";
import { cache } from "react";
import { dashboards, db } from "@/db";

/** Cookie holding the id of the dashboard the user last selected in the sidebar picker. */
export const ACTIVE_DASHBOARD_COOKIE = "active_dashboard";

/** All of the user's dashboards, oldest first. Deduped per request. */
export const getUserDashboards = cache(async (userId: string) => {
  return db.query.dashboards.findMany({
    where: eq(dashboards.userId, userId),
    orderBy: asc(dashboards.createdAt),
  });
});

/** The user's first (primary) dashboard, or undefined if they haven't created one. */
export const getUserDashboard = cache(async (userId: string) => {
  return (await getUserDashboards(userId))[0];
});

/** The selected dashboard (from the cookie), falling back to the first one. */
export const getActiveDashboard = cache(async (userId: string) => {
  const list = await getUserDashboards(userId);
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
