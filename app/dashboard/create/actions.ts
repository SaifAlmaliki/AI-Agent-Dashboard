"use server";

import { redirect } from "next/navigation";
import { dashboards, db } from "@/db";
import {
  DASHBOARD_NAME_MAX,
  isColorKey,
  isIconKey,
  isTemplateKey,
} from "@/lib/dashboard-options";
import { setActiveDashboardCookie } from "@/lib/dashboards";
import { requireUser } from "@/lib/session";

export type CreateDashboardInput = {
  name: string;
  icon: string;
  color: string;
  template: string;
};

export async function createDashboardAction(
  input: CreateDashboardInput,
): Promise<{ error: string }> {
  const user = await requireUser();

  const name = String(input?.name ?? "").trim();
  const { icon, color, template } = input ?? {};
  if (!name) return { error: "Please give your dashboard a name." };
  if (name.length > DASHBOARD_NAME_MAX)
    return { error: `Name must be ${DASHBOARD_NAME_MAX} characters or fewer.` };
  if (!isIconKey(icon) || !isColorKey(color) || !isTemplateKey(template))
    return { error: "Invalid selection. Please try again." };

  let id: string;
  try {
    [{ id }] = await db
      .insert(dashboards)
      .values({ userId: user.id, name, icon, color, template })
      .returning({ id: dashboards.id });
  } catch (err) {
    console.error(err);
    return { error: "Could not create your dashboard. Please try again." };
  }

  // Open the new dashboard right away.
  await setActiveDashboardCookie(id);

  redirect("/dashboard");
}
