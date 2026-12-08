import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { AppSidebar } from "@/components/dashboard/app-sidebar";
import { DashboardHeader } from "@/components/dashboard/dashboard-header";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { TooltipProvider } from "@/components/ui/tooltip";
import { getUserAgents } from "@/lib/agents";
import { tryApi } from "@/lib/api/client";
import { getActiveDashboard, getUserDashboards } from "@/lib/dashboards";
import { requireUser } from "@/lib/session";

/** App shell for signed-in pages: collapsible sidebar + top header. */
export default async function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  const session = await tryApi(requireUser);
  if (!session.ok) return <ServiceUnavailable message={session.message} className="min-h-svh content-center" />;
  const authUser = session.value;
  const [dashboards, active, agents, cookieStore] = await Promise.all([
    getUserDashboards(authUser.id),
    getActiveDashboard(authUser.id),
    getUserAgents(authUser.id),
    cookies(),
  ]);
  // New users must create a dashboard first.
  if (!active) redirect("/dashboard/create");

  const user = {
    name: authUser.name || authUser.email,
    email: authUser.email,
    image: authUser.image,
  };
  // Persisted by SidebarProvider when toggled.
  const defaultOpen = cookieStore.get("sidebar_state")?.value !== "false";

  return (
    <TooltipProvider>
      <SidebarProvider defaultOpen={defaultOpen}>
        <AppSidebar
          user={user}
          dashboards={dashboards.map(({ id, name, icon, color }) => ({ id, name, icon, color }))}
          activeDashboardId={active.id}
          agents={agents.map(({ id, name, avatar, color }) => ({ id, name, avatar, color }))}
          plantEnabled={Boolean(process.env.RCA_API_URL)}
        />
        <SidebarInset className="min-w-0">
          <DashboardHeader
            user={user}
            title="Dashboard"
            agents={agents.map(({ id, name }) => ({ id, name }))}
          />
          {children}
        </SidebarInset>
      </SidebarProvider>
    </TooltipProvider>
  );
}
