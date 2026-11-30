"use client";

import { useState } from "react";
import { appLogoUrl, getApp } from "@/lib/apps/catalog";
import { cn } from "@/lib/utils";

/** Logos sit on white in both themes, since many are dark or multicolored. Falls back to the app's initial. */
export function AppLogo({ slug, className }: { slug: string; className?: string }) {
  const [failed, setFailed] = useState(false);
  const name = getApp(slug)?.name ?? slug;
  return (
    <span className={cn("flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-xl border bg-white p-1.5", className)}>
      {failed ? (
        <span aria-hidden className="text-sm font-semibold text-neutral-600">
          {name[0]}
        </span>
      ) : (
        // A plain img: these are small SVGs from Composio's logo CDN, so there's nothing for the image optimizer to do.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={appLogoUrl(slug)} alt="" loading="lazy" className="size-full object-contain" onError={() => setFailed(true)} />
      )}
    </span>
  );
}
