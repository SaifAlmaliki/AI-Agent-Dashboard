"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

const SECTIONS = [
  { href: "/dashboard/settings/usage", label: "Usage" },
  { href: "/dashboard/settings/account", label: "Account" },
];

const USERS_SECTION = { href: "/dashboard/settings/users", label: "Users" };

/** Section tabs under the Settings heading. Users is for admins only. */
export function SettingsNav({ isAdmin }: { isAdmin: boolean }) {
  const pathname = usePathname();
  const sections = isAdmin ? [...SECTIONS, USERS_SECTION] : SECTIONS;
  return (
    <nav aria-label="Settings sections" className="-mb-px flex gap-5">
      {sections.map(({ href, label }) => {
        const active = pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "border-b-2 pb-2.5 text-sm font-medium transition-colors",
              active ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
