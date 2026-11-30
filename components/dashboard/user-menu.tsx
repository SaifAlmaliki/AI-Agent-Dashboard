"use client";

import Link from "next/link";
import { useTransition } from "react";
import { LogOut, Settings, UserRound } from "lucide-react";
import { signOutAction } from "@/app/(auth)/actions";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

export type WorkspaceUser = { name: string; email: string; image: string | null };

function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const letters = parts.length > 1 ? parts[0][0] + parts[parts.length - 1][0] : name.slice(0, 2);
  return letters.toUpperCase();
}

export function UserAvatar({ user, className }: { user: WorkspaceUser; className?: string }) {
  return (
    <Avatar className={cn("size-8", className)}>
      {user.image && <AvatarImage src={user.image} alt="" />}
      <AvatarFallback className="bg-gradient-to-br from-blue-500 to-blue-700 text-xs font-semibold text-white">
        {initials(user.name)}
      </AvatarFallback>
    </Avatar>
  );
}

/** Dropdown body shared by the sidebar footer and header avatar menus. */
export function UserMenuContent({
  user,
  side = "bottom",
  align = "end",
}: {
  user: WorkspaceUser;
  side?: "top" | "right" | "bottom" | "left";
  align?: "start" | "center" | "end";
}) {
  const [pending, startTransition] = useTransition();

  return (
    <DropdownMenuContent side={side} align={align} sideOffset={8} className="w-64 rounded-xl p-1.5">
      <DropdownMenuGroup>
        <DropdownMenuLabel className="flex items-center gap-2.5 px-2 py-2 font-normal text-foreground">
          <UserAvatar user={user} className="size-9" />
          <div className="grid min-w-0 leading-tight">
            <span className="truncate text-sm font-semibold">{user.name}</span>
            <span className="truncate text-xs text-muted-foreground">{user.email}</span>
          </div>
        </DropdownMenuLabel>
      </DropdownMenuGroup>
      <DropdownMenuSeparator />
      <DropdownMenuGroup>
        <DropdownMenuItem className="gap-2.5 px-2 py-1.5">
          <UserRound />
          Profile
        </DropdownMenuItem>
        <DropdownMenuItem className="gap-2.5 px-2 py-1.5" render={<Link href="/dashboard/settings" />}>
          <Settings />
          Settings
        </DropdownMenuItem>
      </DropdownMenuGroup>
      <DropdownMenuSeparator />
      <DropdownMenuItem
        variant="destructive"
        className="gap-2.5 px-2 py-1.5"
        disabled={pending}
        onClick={() => startTransition(() => signOutAction())}
      >
        <LogOut />
        Sign out
      </DropdownMenuItem>
    </DropdownMenuContent>
  );
}
