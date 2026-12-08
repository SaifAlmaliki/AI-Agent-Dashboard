"use server";

import { redirect } from "next/navigation";
import { userMessage } from "@/lib/api/client";
import { createDashboard } from "@/lib/api/dashboards";
import { isColorKey, isIconKey, isTemplateKey } from "@/lib/dashboard-options";
import { setActiveDashboardCookie } from "@/lib/dashboards";
import { requireApiAuth } from "@/lib/session";

export type CreateDashboardInput = {
  name: string;
  icon: string;
  color: string;
  template: string;
};

export async function createDashboardAction(
  input: CreateDashboardInput,
): Promise<{ error: string }> {
  const auth = await requireApiAuth();

  const { icon, color, template } = input ?? {};
  if (!isIconKey(icon) || !isColorKey(color) || !isTemplateKey(template))
    return { error: "Invalid selection. Please try again." };

  // rca-api checks the name (blank, too long) and answers with the message to show.
  const result = await createDashboard(auth, { name: String(input?.name ?? ""), icon, color, template });
  if (!result.ok) return { error: userMessage(result) };

  // Open the new dashboard right away.
  await setActiveDashboardCookie(result.data.id);

  redirect("/dashboard");
}
