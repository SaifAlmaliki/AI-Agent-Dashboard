"use client";

import type { ReactNode } from "react";
import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";
import { AppLogo } from "@/components/apps/app-logo";
import { getApp } from "@/lib/apps/catalog";
import { cn } from "@/lib/utils";
import type { WidgetDirection, WidgetFigure, WidgetIcon, WidgetItem, WidgetSentiment } from "@/lib/widgets/spec";
import { chipClasses, deltaClass, deltaPillClass, WIDGET_ICON_COMPONENTS, type WidgetThemeClasses } from "@/lib/widgets/themes";

/** The pieces every form is built from, so a number, a change or a row looks the same on every card. */

export const DIRECTION_ICON = { up: ArrowUpRight, down: ArrowDownRight, flat: ArrowRight };

/** Bold digits run about this wide, relative to their height. */
const CHARACTER_WIDTH = 0.62;

/**
 * A number scaled to its box, up to `max` rem. A card's width depends on the page, and a number must never clip.
 * Its parent has to be a container (`@container`) with a width of its own.
 */
export function BigValue({ value, max, theme, className }: { value: string; max: number; theme: WidgetThemeClasses; className?: string }) {
  const fit = 100 / (Math.max(value.length, 1) * CHARACTER_WIDTH);
  return (
    <p title={value} style={{ fontSize: `min(${fit.toFixed(1)}cqw, calc(${max}rem * var(--widget-font-scale, 1)))` }} className={cn("leading-none font-semibold tracking-tight whitespace-nowrap tabular-nums", theme.hero, className)}>
      {value}
    </p>
  );
}

/** A change as quiet colored text with its arrow. */
export function Delta({ figure, theme, className }: { figure: WidgetFigure; theme: WidgetThemeClasses; className?: string }) {
  if (!figure.delta) return null;
  const Icon = figure.direction ? DIRECTION_ICON[figure.direction] : null;
  return (
    <span className={cn("flex min-w-0 items-center gap-0.5 text-[11px] font-medium", deltaClass(figure.sentiment, theme), className)}>
      {Icon && <Icon aria-hidden className="size-3 shrink-0" />}
      <span className="truncate">{figure.delta}</span>
    </span>
  );
}

type Change = { delta?: string | null; direction?: WidgetDirection | null; sentiment?: WidgetSentiment | null };

/** A change as a rounded pill, the way a headline number shows how it moved. */
export function DeltaPill({ change, theme, className }: { change: Change; theme: WidgetThemeClasses; className?: string }) {
  if (!change.delta) return null;
  const Icon = change.direction ? DIRECTION_ICON[change.direction] : null;
  return (
    <span className={cn("inline-flex max-w-full min-w-0 shrink-0 items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[11px] leading-none font-semibold tabular-nums", deltaPillClass(change.sentiment ?? null, theme), className)}>
      {Icon && <Icon aria-hidden className="size-3 shrink-0" />}
      <span className="truncate">{change.delta}</span>
    </span>
  );
}

/** A tiny line for a row. It shows shape only, so the row's value and change carry the reading. */
export function Sparkline({ values, theme, sentiment, className }: { values: number[]; theme: WidgetThemeClasses; sentiment?: WidgetSentiment | null; className?: string }) {
  if (values.length < 2) return null;
  const low = Math.min(...values);
  const range = Math.max(...values) - low || 1;
  const step = 100 / (values.length - 1);
  const points = values.map((value, index) => `${(index * step).toFixed(2)},${(28 - ((value - low) / range) * 24).toFixed(2)}`).join(" ");
  const color = theme.rich ? theme.mark : sentiment === "bad" ? "text-red-500" : sentiment === "good" ? "text-emerald-500" : theme.mark;
  return (
    <svg aria-hidden viewBox="0 0 100 32" preserveAspectRatio="none" className={cn("h-6 w-14 shrink-0 overflow-visible", color, className)}>
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** A label above a value, in a tinted chip. Used for the figures that sit in a row above or below a chart. */
export function StatChip({ figure, theme, index, tinted = false, className }: { figure: WidgetFigure; theme: WidgetThemeClasses; index: number; tinted?: boolean; className?: string }) {
  const chip = chipClasses(theme, index);
  const Icon = figure.icon ? WIDGET_ICON_COMPONENTS[figure.icon] : null;
  return (
    <div className={cn("@container flex min-w-0 flex-col justify-center gap-0.5 rounded-xl px-2 py-1.5", tinted ? chip.bg : "bg-current/[0.06]", className)}>
      <div className="flex min-w-0 items-center gap-1.5">
        {Icon && <Icon aria-hidden className={cn("size-3.5 shrink-0", tinted ? chip.ink : theme.mark)} />}
        <span title={figure.value} className="min-w-0 truncate text-sm leading-5 font-bold tabular-nums">
          {figure.value}
        </span>
      </div>
      <div className="flex min-w-0 items-center justify-between gap-1">
        <span className={cn("min-w-0 truncate text-[10px] leading-3", theme.muted)}>{figure.label}</span>
        <Delta figure={figure} theme={theme} className="hidden text-[10px] @[7.5rem]:flex" />
      </div>
    </div>
  );
}

/** Figures in an even row of chips. */
export function ChipRow({ figures, theme, tinted, className }: { figures: WidgetFigure[]; theme: WidgetThemeClasses; tinted?: boolean; className?: string }) {
  if (figures.length === 0) return null;
  return (
    <div className={cn("grid shrink-0 gap-1.5", className)} style={{ gridTemplateColumns: `repeat(${figures.length}, minmax(0, 1fr))` }}>
      {figures.map((figure, index) => (
        <StatChip key={`${figure.label}-${index}`} figure={figure} theme={theme} index={index} tinted={tinted} />
      ))}
    </div>
  );
}

/** A row that opens its link, if the item has one. */
export function ItemRow({ item, theme, className, children }: { item: WidgetItem; theme: WidgetThemeClasses; className?: string; children: ReactNode }) {
  if (!item.url) {
    return (
      <div title={item.title} className={className}>
        {children}
      </div>
    );
  }
  return (
    <a href={item.url} target="_blank" rel="noopener noreferrer nofollow" title={item.title} className={cn("rounded-md transition-colors", theme.hover, className)}>
      {children}
    </a>
  );
}

/** What leads a row: an app's logo, else its icon on a tile tinted in the row's own hue, else the first letter. */
export function ItemLead({ item, theme, index, className, round = false }: { item: WidgetItem; theme: WidgetThemeClasses; index: number; className?: string; round?: boolean }) {
  if (item.logo && getApp(item.logo)) return <AppLogo slug={item.logo} className={cn("size-7 rounded-lg border-0 p-1", round && "rounded-full", className)} />;
  const chip = chipClasses(theme, index);
  const Icon = item.icon ? WIDGET_ICON_COMPONENTS[item.icon] : null;
  return (
    <span aria-hidden className={cn("flex size-7 shrink-0 items-center justify-center rounded-lg text-xs font-bold", round && "rounded-full", chip.bg, chip.ink, className)}>
      {Icon ? <Icon className="size-3.5" /> : item.title.trim()[0]?.toUpperCase()}
    </span>
  );
}

/** A short status as a badge. Good news is green, bad is red, anything else a quiet gray. */
export function StatusBadge({ item, theme }: { item: WidgetItem; theme: WidgetThemeClasses }) {
  if (!item.status) return null;
  return <span className={cn("shrink-0 rounded-full px-1.5 py-0.5 text-[10px] leading-none font-semibold", deltaPillClass(item.sentiment ?? null, theme))}>{item.status}</span>;
}

/** An icon for a goal or figure, in its own hue. */
export function IconDot({ icon, className }: { icon: WidgetIcon | null | undefined; className?: string }) {
  if (!icon) return null;
  const Icon = WIDGET_ICON_COMPONENTS[icon];
  return <Icon aria-hidden className={cn("size-3.5 shrink-0", className)} />;
}
