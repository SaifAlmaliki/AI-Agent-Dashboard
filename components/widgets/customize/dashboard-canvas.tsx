"use client";

import { useCallback, useState } from "react";
import { Paintbrush } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DashboardCustomizeDrawer } from "@/components/widgets/customize/dashboard-customize-drawer";
import { WidgetGrid } from "@/components/widgets/widget-grid";
import { dashboardColor, dashboardIcon } from "@/lib/dashboard-options";
import { cn } from "@/lib/utils";
import { autoInk, backgroundStyle, imageLayerStyle, type DashboardAppearance } from "@/lib/widgets/appearance";
import type { WidgetRecord } from "@/lib/widgets/spec";

type DashboardSummary = { id: string; name: string; icon: string; color: string };

/** The dashboard page: its background, title and widgets. The background is drawn here so its drawer can preview it live. */
export function DashboardCanvas({
  dashboard,
  appearance: initialAppearance,
  widgets,
  firstAgentId,
}: {
  dashboard: DashboardSummary;
  appearance: DashboardAppearance;
  widgets: WidgetRecord[];
  firstAgentId: string | null;
}) {
  const [saved, setSaved] = useState(initialAppearance);
  const [draft, setDraft] = useState<DashboardAppearance | null>(null);
  const [customizing, setCustomizing] = useState(false);
  const appearance = draft ?? saved;
  const { background } = appearance;
  const ink = autoInk(background);
  const Icon = dashboardIcon(dashboard.icon);

  const preview = useCallback((next: DashboardAppearance | null) => setDraft(next), []);
  const save = async (next: DashboardAppearance) => {
    const response = await fetch(`/api/dashboards/${dashboard.id}/appearance`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ appearance: next }),
    }).catch(() => undefined);
    if (!response?.ok) return false;
    setSaved(next);
    return true;
  };

  return (
    <div className="relative isolate flex flex-1 flex-col" style={{ ...backgroundStyle(background), color: ink ?? undefined }}>
      {background.kind === "image" && (
        <>
          <span aria-hidden className="pointer-events-none absolute inset-0 -z-10 bg-cover bg-fixed bg-center" style={imageLayerStyle(background.url)} />
          <span aria-hidden className="pointer-events-none absolute inset-0 -z-10 bg-black" style={{ opacity: background.dim / 100 }} />
        </>
      )}
      {appearance.pattern !== "none" && <span aria-hidden className={cn("pointer-events-none absolute inset-0 -z-10", `dashboard-pattern-${appearance.pattern}`)} />}

      <div className="flex flex-1 flex-col gap-6 p-4 sm:p-6 lg:p-8">
        <div className="flex items-center gap-3">
          <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-white shadow-md", dashboardColor(dashboard.color).tile)}>
            <Icon className="size-5" />
          </span>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-xl font-bold tracking-tight">{dashboard.name}</h1>
            <p className={cn("text-sm", ink ? "opacity-75" : "text-muted-foreground")}>Drag widgets to arrange them, or drag a corner to resize.</p>
          </div>
          <Button variant="outline" size="sm" onClick={() => setCustomizing(true)} className={cn("shrink-0", ink && "border-current/25 bg-white/10 text-current backdrop-blur-sm hover:bg-white/20 hover:text-current dark:bg-white/10")}>
            <Paintbrush />
            <span className="hidden sm:inline">Customize</span>
          </Button>
        </div>
        {/* Keyed so switching dashboards starts from the new dashboard's widgets. */}
        <WidgetGrid key={dashboard.id} dashboardId={dashboard.id} initial={widgets} firstAgentId={firstAgentId} compact={appearance.compact} />
      </div>

      <DashboardCustomizeDrawer open={customizing} saved={saved} onPreview={preview} onSave={save} onClose={() => setCustomizing(false)} />
    </div>
  );
}
