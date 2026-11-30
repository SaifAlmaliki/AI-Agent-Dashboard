"use client";

import { useState } from "react";
import { ChevronDown, LayoutGrid } from "lucide-react";
import { WidgetCard, type WidgetActions } from "@/components/widgets/widget-card";
import { cn } from "@/lib/utils";
import type { WidgetRecord } from "@/lib/widgets/spec";

/** Large is taller than a chat can spare, so it's drawn at Medium here. Its full size is on the dashboard. */
const SIZE_NOTE = { large: "on dashboard" };

/** This agent's widgets above its chat, in a row that scrolls sideways. It can fold away to give the chat its height back. */
export function WidgetStrip({ widgets, actions }: { widgets: WidgetRecord[]; actions: WidgetActions }) {
  const [open, setOpen] = useState(true);
  if (widgets.length === 0) return null;

  return (
    <section aria-label="Widgets" className="shrink-0 border-b bg-card/40">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex h-9 w-full items-center gap-1.5 px-4 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground sm:px-6">
        <LayoutGrid aria-hidden className="size-3.5" />
        Widgets
        <span className="tabular-nums">({widgets.length})</span>
        <ChevronDown aria-hidden className={cn("ml-auto size-4 transition-transform", !open && "-rotate-90")} />
      </button>
      {open && (
        // Focusable so the keyboard can scroll it too.
        <ul tabIndex={0} aria-label="Widgets, scrolls sideways" className="flex snap-x gap-3 overflow-x-auto scroll-smooth px-4 pb-3 outline-none [scrollbar-width:none] [&::-webkit-scrollbar]:hidden focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset sm:px-6">
          {widgets.map((widget) => (
            <li key={widget.id} className={cn("h-44 shrink-0 snap-start", widget.size === "small" ? "w-44" : "w-80")}>
              <WidgetCard widget={widget} shownSize={widget.size === "large" ? "medium" : widget.size} actions={actions} sizeNote={SIZE_NOTE} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
