import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { DashboardCanvas } from "@/components/widgets/customize/dashboard-canvas";
import { getUserAgents } from "@/lib/agents";
import { getActiveDashboard } from "@/lib/dashboards";
import { requireUser } from "@/lib/session";
import { readDashboardAppearance } from "@/lib/widgets/appearance";
import { listWidgets } from "@/lib/widgets/store";

export const metadata: Metadata = { title: "Dashboard" };

export default async function DashboardPage() {
  const user = await requireUser();
  const dashboard = await getActiveDashboard(user.id);
  if (!dashboard) redirect("/dashboard/create");

  const [widgets, agents] = await Promise.all([listWidgets(user.id, { dashboardId: dashboard.id }), getUserAgents(user.id)]);

  return (
    // Keyed so switching dashboards starts from the new dashboard's look and widgets.
    <DashboardCanvas
      key={dashboard.id}
      dashboard={{ id: dashboard.id, name: dashboard.name, icon: dashboard.icon, color: dashboard.color }}
      appearance={readDashboardAppearance(dashboard.appearance)}
      widgets={widgets}
      firstAgentId={agents[0]?.id ?? null}
    />
  );
}
