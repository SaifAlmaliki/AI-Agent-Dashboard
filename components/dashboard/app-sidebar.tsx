"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useOptimistic, useState, useTransition } from "react";
import { Activity, Blocks, Bot, Check, ChevronsUpDown, Factory, LayoutDashboard, Plus, ScrollText, Settings, Siren, Sparkles } from "lucide-react";
import { selectDashboardAction } from "@/app/dashboard/actions";
import { LogoMark, LogoText } from "@/components/brand/logo";
import { AgentAvatar } from "@/components/dashboard/agent-avatar";
import { CreateAgentDialog } from "@/components/dashboard/create-agent-dialog";
import { DeleteAgentButton } from "@/components/dashboard/delete-agent-button";
import { UserAvatar, UserMenuContent, type WorkspaceUser } from "@/components/dashboard/user-menu";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar";
import { dashboardColor, dashboardIcon } from "@/lib/dashboard-options";
import { plantCopy } from "@/lib/rca/copy";
import { TRENDS_PATH } from "@/lib/rca/trends";
import { cn } from "@/lib/utils";

/** Primary nav items: taller, larger text/icon, primary-tinted active state (icon mode keeps the stock 32px square). */
const NAV_ITEM_CLASS =
  "h-10 gap-3 px-3 text-[14px] font-medium text-sidebar-foreground/80 [&_svg]:size-[18px] group-data-[collapsible=icon]:[&_svg]:size-4 data-active:bg-primary/10 data-active:font-semibold data-active:text-primary data-active:hover:bg-primary/15 data-active:hover:text-primary"

export type SidebarDashboard = { id: string; name: string; icon: string; color: string };
/** `avatar` is a key from AGENT_AVATARS, `color` a key from DASHBOARD_COLORS. */
export type SidebarAgent = { id: string; name: string; color: string; avatar: string };

export function AppSidebar({
  user,
  dashboards,
  activeDashboardId,
  agents,
  plantEnabled,
}: {
  user: WorkspaceUser;
  dashboards: SidebarDashboard[];
  activeDashboardId: string;
  agents: SidebarAgent[];
  /** The app is configured for the plant twin (RCA_API_URL is set); otherwise the Plant group is hidden. */
  plantEnabled: boolean;
}) {
  const pathname = usePathname();
  const { isMobile, state, setOpenMobile } = useSidebar();
  const collapsed = state === "collapsed" && !isMobile;
  const [createAgentOpen, setCreateAgentOpen] = useState(false);
  const [newAgentId, setNewAgentId] = useState<string>();

  return (
    <>
      <Sidebar collapsible="icon">
        <SidebarHeader className="gap-3 pt-3">
          <SidebarMenu>
            <SidebarMenuItem>
              <SidebarMenuButton
                size="lg"
                className="h-auto overflow-visible py-2 hover:bg-transparent active:bg-transparent"
                render={<Link href="/dashboard" />}
              >
                <LogoMark className="size-8 shrink-0 rounded-lg shadow-md" />
                <div className="min-w-0 group-data-[collapsible=icon]:hidden">
                  <LogoText taglineClassName="max-w-44" />
                </div>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>

          <DashboardSwitcher dashboards={dashboards} activeId={activeDashboardId} collapsed={collapsed} />
        </SidebarHeader>

        <SidebarContent>
          <SidebarGroup>
            <SidebarMenu className="gap-2">
              <SidebarMenuItem>
                <SidebarMenuButton
                  tooltip="Dashboard"
                  isActive={pathname === "/dashboard"}
                  className={NAV_ITEM_CLASS}
                  render={<Link href="/dashboard" />}
                >
                  <LayoutDashboard />
                  <span>Dashboard</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton
                  tooltip="Apps"
                  isActive={pathname === "/dashboard/apps"}
                  className={NAV_ITEM_CLASS}
                  render={<Link href="/dashboard/apps" onClick={() => setOpenMobile(false)} />}
                >
                  <Blocks />
                  <span>Apps</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton
                  tooltip="Create AI Agent"
                  className="h-10 justify-center bg-primary font-medium text-primary-foreground shadow-md shadow-primary/25 hover:bg-primary/90 hover:text-primary-foreground active:bg-primary/90 active:text-primary-foreground"
                  onClick={() => {
                    // The mobile sidebar is a sheet: close it so the dialog isn't stacked on top of it.
                    setOpenMobile(false);
                    setCreateAgentOpen(true);
                  }}
                >
                  <Plus />
                  <span>Create AI Agent</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroup>

          {plantEnabled ? (
            <SidebarGroup>
              <SidebarGroupLabel>{plantCopy.nav.group}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu className="gap-1">
                  <SidebarMenuItem>
                    <SidebarMenuButton
                      tooltip={plantCopy.nav.overview}
                      isActive={pathname === "/dashboard/plant" || pathname.startsWith("/dashboard/plant/stackers")}
                      className={NAV_ITEM_CLASS}
                      render={<Link href="/dashboard/plant" onClick={() => setOpenMobile(false)} />}
                    >
                      <Factory />
                      <span>{plantCopy.nav.overview}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                  <SidebarMenuItem>
                    <SidebarMenuButton
                      tooltip={plantCopy.nav.incidents}
                      isActive={pathname.startsWith("/dashboard/plant/incidents")}
                      className={NAV_ITEM_CLASS}
                      render={<Link href="/dashboard/plant/incidents" onClick={() => setOpenMobile(false)} />}
                    >
                      <Siren />
                      <span>{plantCopy.nav.incidents}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                  <SidebarMenuItem>
                    <SidebarMenuButton
                      tooltip={plantCopy.nav.alarmJournal}
                      isActive={pathname.startsWith("/dashboard/plant/alarms")}
                      className={NAV_ITEM_CLASS}
                      render={<Link href="/dashboard/plant/alarms" onClick={() => setOpenMobile(false)} />}
                    >
                      <ScrollText />
                      <span>{plantCopy.nav.alarmJournal}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                  <SidebarMenuItem>
                    <SidebarMenuButton
                      tooltip={plantCopy.nav.liveTrends}
                      isActive={pathname.startsWith(TRENDS_PATH)}
                      className={NAV_ITEM_CLASS}
                      render={<Link href={TRENDS_PATH} onClick={() => setOpenMobile(false)} />}
                    >
                      <Activity />
                      <span>{plantCopy.nav.liveTrends}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ) : null}

          <SidebarGroup>
            <SidebarGroupLabel>
              AI Agents
              {agents.length > 0 && <span className="ml-auto tabular-nums">{agents.length}</span>}
            </SidebarGroupLabel>
            <SidebarGroupContent>
              {agents.length > 0 ? (
                <SidebarMenu className="gap-1">
                  {agents.map((agent) => (
                    <SidebarMenuItem
                      key={agent.id}
                      className={cn(agent.id === newAgentId && "animate-in fade-in-0 slide-in-from-left-2 duration-300")}
                    >
                      <SidebarMenuButton
                        tooltip={agent.name}
                        isActive={pathname === `/dashboard/agents/${agent.id}`}
                        className="h-12 gap-3 px-2 text-[15px] font-medium group-data-[collapsible=icon]:p-1! data-active:bg-primary/10 data-active:font-semibold data-active:text-primary data-active:hover:bg-primary/15 data-active:hover:text-primary"
                        render={<Link href={`/dashboard/agents/${agent.id}`} onClick={() => setOpenMobile(false)} />}
                      >
                        <AgentAvatar
                          avatar={agent.avatar}
                          color={agent.color}
                          className="size-9 rounded-xl group-data-[collapsible=icon]:size-6 group-data-[collapsible=icon]:rounded-lg"
                        />
                        <span>{agent.name}</span>
                      </SidebarMenuButton>
                      <DeleteAgentButton agent={agent} placement="sidebar" />
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              ) : (
                <AgentsEmptyState />
              )}
            </SidebarGroupContent>
          </SidebarGroup>
        </SidebarContent>

        <SidebarFooter className="border-t border-sidebar-border">
          <SidebarMenu className="gap-1">
            <SidebarMenuItem>
              <SidebarMenuButton
                tooltip="Settings"
                className={NAV_ITEM_CLASS}
                isActive={pathname.startsWith("/dashboard/settings")}
                render={<Link href="/dashboard/settings" onClick={() => setOpenMobile(false)} />}
              >
                <Settings />
                <span>Settings</span>
              </SidebarMenuButton>
            </SidebarMenuItem>
            <SidebarMenuItem>
              <DropdownMenu>
                <DropdownMenuTrigger
                  render={<SidebarMenuButton size="lg" className="data-popup-open:bg-sidebar-accent" />}
                >
                  <UserAvatar user={user} />
                  <div className="grid min-w-0 flex-1 leading-tight">
                    <span className="truncate text-sm font-semibold">{user.name}</span>
                    <span className="truncate text-xs text-muted-foreground">{user.email}</span>
                  </div>
                  <ChevronsUpDown className="ml-auto text-muted-foreground" />
                </DropdownMenuTrigger>
                <UserMenuContent user={user} side={isMobile ? "top" : "right"} align="end" />
              </DropdownMenu>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      {/* Outside <Sidebar>: on mobile the sidebar sheet unmounts when closed, and would take the dialog with it. */}
      <CreateAgentDialog open={createAgentOpen} onOpenChange={setCreateAgentOpen} onCreated={setNewAgentId} />
    </>
  );
}

function DashboardTile({ icon, color, className }: { icon: string; color: string; className?: string }) {
  const Icon = dashboardIcon(icon);
  return (
    <span
      className={cn(
        "flex size-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br text-white shadow-sm",
        dashboardColor(color).tile,
        className,
      )}
    >
      <Icon className="size-4" />
    </span>
  );
}

function DashboardSwitcher({
  dashboards,
  activeId,
  collapsed,
}: {
  dashboards: SidebarDashboard[];
  activeId: string;
  collapsed: boolean;
}) {
  const router = useRouter();
  const { setOpenMobile } = useSidebar();
  const [, startTransition] = useTransition();
  const [optimisticId, setOptimisticId] = useOptimistic(activeId);
  const active = dashboards.find((d) => d.id === optimisticId) ?? dashboards[0];

  function select(id: string) {
    if (id === optimisticId) return;
    setOpenMobile(false);
    startTransition(async () => {
      setOptimisticId(id);
      await selectDashboardAction(id);
    });
  }

  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <SidebarMenuButton
                size="lg"
                variant="outline"
                className="h-13 px-2.5 group-data-[collapsible=icon]:shadow-none data-popup-open:bg-sidebar-accent"
              />
            }
          >
            <DashboardTile icon={active.icon} color={active.color} />
            <div className="grid min-w-0 flex-1 leading-tight">
              <span className="text-[11px] font-medium text-muted-foreground">Dashboard</span>
              <span className="truncate text-sm font-semibold">{active.name}</span>
            </div>
            <ChevronsUpDown className="ml-auto text-muted-foreground" />
          </DropdownMenuTrigger>
          <DropdownMenuContent
            side={collapsed ? "right" : "bottom"}
            align="start"
            sideOffset={collapsed ? 12 : 6}
            className="min-w-64 rounded-xl p-1.5"
          >
            <DropdownMenuGroup>
              <DropdownMenuLabel className="px-2">Your dashboards</DropdownMenuLabel>
              {dashboards.map((d) => (
                <DropdownMenuItem key={d.id} className="gap-2.5 px-2 py-1.5" onClick={() => select(d.id)}>
                  <DashboardTile icon={d.icon} color={d.color} className="size-7 rounded-md" />
                  <span className="flex-1 truncate">{d.name}</span>
                  {d.id === active.id && <Check className="text-primary" />}
                </DropdownMenuItem>
              ))}
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="gap-2.5 px-2 py-1.5 text-muted-foreground"
              onClick={() => router.push("/dashboard/create")}
            >
              <span className="flex size-7 items-center justify-center rounded-md border border-dashed">
                <Plus />
              </span>
              Create new dashboard
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

function AgentsEmptyState() {
  return (
    <div className="mx-1 mt-1 flex flex-col items-center rounded-xl border border-dashed border-sidebar-border bg-sidebar-accent/30 px-4 py-6 text-center group-data-[collapsible=icon]:hidden">
      <div className="mb-3 flex items-center">
        <span className="flex size-8 items-center justify-center rounded-full bg-muted text-muted-foreground ring-2 ring-sidebar">
          <Sparkles className="size-3.5" />
        </span>
        <span className="z-10 -mx-2 flex size-10 items-center justify-center rounded-full bg-gradient-to-br from-blue-500 to-blue-700 text-white shadow-lg shadow-primary/30 ring-2 ring-sidebar">
          <Bot className="size-5" />
        </span>
        <span className="flex size-8 items-center justify-center rounded-full bg-muted text-muted-foreground ring-2 ring-sidebar">
          <Sparkles className="size-3.5" />
        </span>
      </div>
      <p className="text-sm font-semibold">No agents yet</p>
      <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
        Create your first AI agent bot and it will appear here.
      </p>
    </div>
  );
}
