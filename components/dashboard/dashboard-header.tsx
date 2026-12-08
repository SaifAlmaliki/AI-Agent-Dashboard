"use client";

import { usePathname } from "next/navigation";
import { Bell, BellOff } from "lucide-react";
import { UserAvatar, UserMenuContent, type WorkspaceUser } from "@/components/dashboard/user-menu";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { plantCopy } from "@/lib/rca/copy";

export function DashboardHeader({
  user,
  title,
  agents,
}: {
  user: WorkspaceUser;
  title: string;
  agents: { id: string; name: string }[];
}) {
  const pathname = usePathname();
  const agentName = agents.find((agent) => pathname === `/dashboard/agents/${agent.id}`)?.name;
  const pageTitle = pathname === "/dashboard/apps"
    ? "Apps"
    : pathname.startsWith("/dashboard/settings")
      ? "Settings"
      : pathname.startsWith("/dashboard/plant")
        ? plantCopy.nav.group
        : title;

  return (
    <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur-md sm:px-4">
      <SidebarTrigger className="size-8 text-muted-foreground hover:text-foreground" title="Toggle sidebar (⌘B)" />
      <span className="mx-1 h-4 w-px bg-border" />
      <span className="truncate text-sm font-semibold">{agentName ?? pageTitle}</span>

      <div className="ml-auto flex items-center gap-1.5">
        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <Button
                variant="ghost"
                size="icon"
                className="size-9 rounded-full text-muted-foreground hover:text-foreground"
                aria-label="Notifications"
              />
            }
          >
            <Bell className="size-[18px]" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" sideOffset={8} className="w-80 rounded-xl p-0">
            <DropdownMenuGroup>
              <DropdownMenuLabel className="border-b px-4 py-3 text-sm font-semibold text-foreground">
                Notifications
              </DropdownMenuLabel>
            </DropdownMenuGroup>
            <div className="flex flex-col items-center px-6 py-10 text-center">
              <span className="flex size-11 items-center justify-center rounded-full bg-muted text-muted-foreground">
                <BellOff className="size-5" />
              </span>
              <p className="mt-3 text-sm font-semibold">You&apos;re all caught up</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Updates from your agents will show up here.
              </p>
            </div>
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <button
                type="button"
                aria-label="Account menu"
                className="rounded-full ring-offset-2 ring-offset-background transition outline-none hover:ring-2 hover:ring-primary/30 focus-visible:ring-2 focus-visible:ring-ring data-popup-open:ring-2 data-popup-open:ring-primary/40"
              />
            }
          >
            <UserAvatar user={user} />
          </DropdownMenuTrigger>
          <UserMenuContent user={user} />
        </DropdownMenu>
      </div>
    </header>
  );
}
