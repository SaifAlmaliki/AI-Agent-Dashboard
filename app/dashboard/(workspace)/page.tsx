import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { DashboardCanvas } from "@/components/widgets/customize/dashboard-canvas";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { getUserAgents } from "@/lib/api/agents";
import { tryApi } from "@/lib/api/client";
import { getActiveDashboard } from "@/lib/dashboards";
import { listWidgets } from "@/lib/api/widgets";
import { requireApiAuth } from "@/lib/session";
import { readDashboardAppearance } from "@/lib/widgets/appearance";

export const metadata: Metadata = { title: "Dashboard" };

export default async function DashboardPage() {
  const auth = await requireApiAuth();
  const loaded = await tryApi(() => Promise.all([getActiveDashboard(auth), getUserAgents(auth)]));
  if (!loaded.ok) return <ServiceUnavailable message={loaded.message} />;
  const [dashboard, agents] = loaded.value;
  if (!dashboard) redirect("/dashboard/create");

  const widgets = await tryApi(() => listWidgets(auth, { dashboardId: dashboard.id }));
  if (!widgets.ok) return <ServiceUnavailable message={widgets.message} />;

  return (
    // Keyed so switching dashboards starts from the new dashboard's look and widgets.
    <DashboardCanvas
      key={dashboard.id}
      dashboard={{ id: dashboard.id, name: dashboard.name, icon: dashboard.icon, color: dashboard.color }}
      appearance={readDashboardAppearance(dashboard.appearance)}
      widgets={widgets.value}
      firstAgentId={agents[0]?.id ?? null}
    />
  );
}
