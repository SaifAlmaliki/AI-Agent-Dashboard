import Link from "next/link";
import { cn } from "@/lib/utils";

export const APP_NAME = "blyzk";
export const APP_TAGLINE = "the intelligence behind industry";
export const APP_DOMAIN = "blyzk.com";
export const APP_URL = `https://${APP_DOMAIN}`;

/** Brand tile: a 2×2 board whose diagonal tiles form an X. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex size-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-blue-700 text-white shadow-lg shadow-blue-600/30",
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

/** Wordmark with the slogan directly underneath. */
export function LogoText({ className, taglineClassName }: { className?: string; taglineClassName?: string }) {
  return (
    <span className={cn("flex min-w-0 flex-col leading-none", className)}>
      <span className="text-[15px] font-bold tracking-tight">{APP_NAME}</span>
      <span className={cn("mt-1 text-[10px] font-medium leading-snug text-muted-foreground", taglineClassName)}>
        {APP_TAGLINE}
      </span>
    </span>
  );
}

export function Logo({
  href = "/",
  className,
  taglineClassName,
}: {
  href?: string;
  className?: string;
  taglineClassName?: string;
}) {
  return (
    <Link href={href} className={cn("flex items-center gap-2.5", className)} aria-label={`${APP_NAME}, ${APP_TAGLINE}`}>
      <LogoMark />
      <LogoText taglineClassName={taglineClassName} />
    </Link>
  );
}
