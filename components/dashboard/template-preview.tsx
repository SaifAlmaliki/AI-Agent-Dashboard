import { Plus } from "lucide-react";
import type { DashboardColorKey, DashboardTemplateKey } from "@/lib/dashboard-options";
import { DASHBOARD_COLORS } from "@/lib/dashboard-options";
import { cn } from "@/lib/utils";

const BARS = [40, 65, 50, 80, 60, 95, 70];

/** Placeholder wireframe preview of a dashboard template, tinted with the chosen color. */
export function TemplatePreview({
  template,
  color,
  className,
}: {
  template: DashboardTemplateKey;
  color: DashboardColorKey;
  className?: string;
}) {
  const c = DASHBOARD_COLORS[color];
  const line = "h-1.5 rounded-full bg-foreground/10";
  const panel = "rounded-md border border-foreground/5 bg-card";

  return (
    <div
      aria-hidden="true"
      className={cn("relative aspect-[16/10] overflow-hidden rounded-xl bg-muted/60 p-2.5", className)}
    >
      {template === "blank" && (
        <div className="flex size-full flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-foreground/10">
          <span className={cn("flex size-8 items-center justify-center rounded-lg", c.soft)}>
            <Plus className="size-4 text-foreground/50" />
          </span>
          <span className={cn(line, "w-16")} />
        </div>
      )}

      {template === "creator" && (
        <div className="grid size-full grid-cols-3 grid-rows-[auto_1fr] gap-1.5">
          {[0, 1, 2].map((i) => (
            <div key={i} className={cn(panel, "space-y-1 p-1.5")}>
              <span className={cn(line, "block w-2/3")} />
              <span className={cn("block h-2.5 w-1/2 rounded", i === 0 ? c.strong : "bg-foreground/15")} />
            </div>
          ))}
          <div className={cn(panel, "col-span-2 flex items-end p-1.5")}>
            <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="h-full w-full">
              <path d="M0 35 L15 28 L30 30 L45 18 L60 22 L75 10 L100 6 L100 40 L0 40 Z" className="fill-foreground/5" />
              <path d="M0 35 L15 28 L30 30 L45 18 L60 22 L75 10 L100 6" fill="none" strokeWidth="2.5" className={cn("stroke-current", c.text)} />
            </svg>
          </div>
          <div className={cn(panel, "space-y-1.5 p-1.5")}>
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="flex items-center gap-1">
                <span className={cn("size-2.5 shrink-0 rounded-sm", i === 0 ? c.strong : c.soft)} />
                <span className={cn(line, "flex-1")} />
              </div>
            ))}
          </div>
        </div>
      )}

      {template === "daily" && (
        <div className="grid size-full grid-cols-[1.2fr_1fr] gap-1.5">
          <div className={cn(panel, "grid grid-cols-7 content-start gap-0.5 p-1.5")}>
            {Array.from({ length: 28 }, (_, i) => (
              <span
                key={i}
                className={cn(
                  "aspect-square rounded-[3px]",
                  i === 10 ? c.strong : [3, 12, 17, 23].includes(i) ? c.soft : "bg-foreground/5",
                )}
              />
            ))}
          </div>
          <div className={cn(panel, "space-y-1.5 p-1.5")}>
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="flex items-center gap-1">
                <span
                  className={cn(
                    "size-2 shrink-0 rounded-full border",
                    i < 2 ? cn(c.strong, "border-transparent") : "border-foreground/20",
                  )}
                />
                <span className={cn(line, i < 2 ? "w-1/2 opacity-60" : "flex-1")} />
              </div>
            ))}
          </div>
        </div>
      )}

      {template === "business" && (
        <div className="grid size-full grid-cols-4 grid-rows-[auto_1fr] gap-1.5">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className={cn(panel, "space-y-1 p-1.5")}>
              <span className={cn(line, "block w-3/4")} />
              <span className={cn("block h-2 w-1/2 rounded", i === 0 ? c.strong : "bg-foreground/15")} />
            </div>
          ))}
          <div className={cn(panel, "col-span-3 flex items-end gap-1 p-1.5")}>
            {BARS.map((h, i) => (
              <span
                key={i}
                style={{ height: `${h}%` }}
                className={cn("flex-1 rounded-t-sm", i === 5 ? c.strong : c.soft)}
              />
            ))}
          </div>
          <div className={cn(panel, "space-y-1.5 p-1.5")}>
            {[0, 1, 2, 3].map((i) => (
              <span key={i} className={cn(line, "block")} />
            ))}
          </div>
        </div>
      )}

      {template === "developer" && (
        <div className="grid size-full grid-cols-[1fr_1.6fr] gap-1.5">
          <div className={cn(panel, "space-y-1.5 p-1.5")}>
            {["bg-emerald-500", "bg-emerald-500", "bg-amber-500", "bg-emerald-500", "bg-rose-500"].map((dot, i) => (
              <div key={i} className="flex items-center gap-1">
                <span className={cn("size-1.5 shrink-0 rounded-full", dot)} />
                <span className={cn(line, "flex-1")} />
              </div>
            ))}
          </div>
          <div className="space-y-1 rounded-md bg-slate-900 p-1.5 dark:bg-black/60">
            <div className="mb-1.5 flex gap-0.5">
              {[0, 1, 2].map((i) => (
                <span key={i} className="size-1 rounded-full bg-white/25" />
              ))}
            </div>
            {[70, 45, 85, 30, 60].map((w, i) => (
              <span
                key={i}
                style={{ width: `${w}%` }}
                className={cn("block h-1 rounded-full", i === 2 ? c.strong : "bg-white/20")}
              />
            ))}
          </div>
        </div>
      )}

      {template === "marketing" && (
        <div className="grid size-full grid-cols-[1.4fr_1fr] gap-1.5">
          <div className={cn(panel, "flex flex-col items-center justify-center gap-1 p-1.5")}>
            {[100, 78, 56, 34].map((w, i) => (
              <span
                key={i}
                style={{ width: `${w}%` }}
                className={cn("block h-2 rounded-sm", i === 0 ? c.strong : c.soft)}
              />
            ))}
          </div>
          <div className={cn(panel, "flex items-center justify-center p-1.5")}>
            <svg viewBox="0 0 36 36" className="size-3/4 -rotate-90">
              <circle cx="18" cy="18" r="14" fill="none" strokeWidth="6" className="stroke-foreground/10" />
              <circle
                cx="18"
                cy="18"
                r="14"
                fill="none"
                strokeWidth="6"
                strokeDasharray="58 88"
                className={cn("stroke-current", c.text)}
              />
            </svg>
          </div>
        </div>
      )}
    </div>
  );
}

