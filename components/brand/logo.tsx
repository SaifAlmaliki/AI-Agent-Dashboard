import Link from "next/link";
import { cn } from "@/lib/utils";

export const APP_NAME = "XBoard.ai";

/** Brand tile: a 2×2 board whose diagonal tiles form an X. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-blue-700 text-white shadow-lg shadow-blue-600/30",
        className,
      )}
    >
      <svg viewBox="0 0 24 24" fill="none" aria-hidden className="size-[55%]">
        <rect x="3" y="3" width="8" height="8" rx="2.2" fill="currentColor" />
        <rect x="13" y="13" width="8" height="8" rx="2.2" fill="currentColor" />
        <rect x="13" y="3" width="8" height="8" rx="2.2" fill="currentColor" opacity=".45" />
        <rect x="3" y="13" width="8" height="8" rx="2.2" fill="currentColor" opacity=".45" />
      </svg>
    </span>
  );
}

export function LogoText({ className }: { className?: string }) {
  return (
    <span className={cn("text-[15px] font-bold tracking-tight", className)}>
      XBoard<span className="text-primary">.ai</span>
    </span>
  );
}

export function Logo({ href = "/", className }: { href?: string; className?: string }) {
  return (
    <Link href={href} className={cn("flex items-center gap-2.5", className)} aria-label={`${APP_NAME} home`}>
      <LogoMark />
      <LogoText />
    </Link>
  );
}
