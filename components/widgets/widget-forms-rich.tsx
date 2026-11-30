"use client";

import type { ComponentType, ReactNode } from "react";
import { Check, ChevronRight } from "lucide-react";
import { WidgetArt } from "@/components/widgets/widget-art";
import { WidgetChart } from "@/components/widgets/widget-chart";
import type { Shared } from "@/components/widgets/widget-forms";
import { BigValue, ChipRow, DeltaPill, IconDot, ItemLead, ItemRow, Sparkline, StatusBadge } from "@/components/widgets/widget-parts";
import { cn } from "@/lib/utils";
import { widgetFigures, widgetGoals, type WidgetData, type WidgetFigure, type WidgetForm, type WidgetGoal, type WidgetIllustration, type WidgetItem, type WidgetSize } from "@/lib/widgets/spec";
import { chipClasses, WIDGET_ICON_COMPONENTS, type WidgetThemeClasses } from "@/lib/widgets/themes";

/**
 * The composed forms: cards built from several parts, such as numbers over a chart, rows with logos and sparklines, a checklist
 * under its progress, or rings for separate goals. Each is its own layout, so two of them never read as recolors of each other.
 */

type RichProps = Shared & { illustration: WidgetIllustration | null; outlined: boolean };

const by = <T,>(size: WidgetSize, values: Record<WidgetSize, T>) => values[size];

/** A big value with its change beside it and its label below. */
function Hero({ figure, max, theme, title, className }: { figure: WidgetFigure; max: number; theme: WidgetThemeClasses; title: string; className?: string }) {
  const showLabel = figure.label.trim().toLowerCase() !== title.trim().toLowerCase();
  return (
    <div className={cn("min-w-0 shrink-0", className)}>
      <div className="flex min-w-0 items-start gap-2">
        <div className="@container min-w-0 flex-1">
          <BigValue value={figure.value} max={max} theme={theme} />
        </div>
        <DeltaPill change={figure} theme={theme} className="mt-0.5 max-w-[45%]" />
      </div>
      {showLabel && <p className={cn("mt-1 truncate text-[11px] leading-4", theme.muted)}>{figure.label}</p>}
    </div>
  );
}

/** A surface inside the card: a light wash on color, a quiet gray on white. */
const inset = (theme: WidgetThemeClasses) => (theme.rich ? "bg-current/10" : "bg-slate-500/[0.06] dark:bg-white/[0.06]");

/* ---------- Overview: a strip of numbers over a chart ---------- */

function OverviewForm({ data, size, theme, interactive }: RichProps) {
  const figures = widgetFigures(data).slice(0, by(size, { small: 2, medium: 3, large: 4 }));
  return (
    <div className="flex h-full min-w-0 flex-col gap-1.5">
      <ChipRow figures={figures} theme={theme} />
      <div className="-mx-1 -mb-1 min-h-0 flex-1">
        <WidgetChart series={data.series!} form="area" size={size} theme={theme} interactive={interactive} bleed={size !== "large"} />
      </div>
    </div>
  );
}

/* ---------- Rows: one line per thing, with its number, change and sparkline ---------- */

function RowsForm({ data, size, theme }: RichProps) {
  const rows = data.items.filter((item) => item.value).slice(0, by(size, { small: 3, medium: 3, large: 6 }));
  return (
    <ul className={cn("flex h-full min-w-0 flex-col divide-y", theme.divider)}>
      {rows.map((item, index) => (
        <li key={index} className={cn("flex min-h-0 min-w-0 items-center", size === "large" ? "h-12" : "flex-1")}>
          <ItemRow item={item} theme={theme} className="-mx-1 flex w-full min-w-0 items-center gap-2 px-1 py-0.5">
            <ItemLead item={item} theme={theme} index={index} className={size === "small" ? "size-5 rounded-md text-[10px]" : undefined} />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-xs leading-4 font-semibold">{item.title}</span>
              {size === "large" && (item.subtitle || item.meta) && <span className={cn("block truncate text-[11px] leading-4", theme.muted)}>{item.subtitle ?? item.meta}</span>}
            </span>
            {size !== "small" && item.trend && <Sparkline values={item.trend} theme={theme} sentiment={item.sentiment} className="hidden @[22rem]/face:block" />}
            <span className="shrink-0 text-right text-xs leading-4 font-bold tabular-nums">{item.value}</span>
            {size !== "small" && <DeltaPill change={item} theme={theme} className="w-16 justify-center" />}
          </ItemRow>
        </li>
      ))}
    </ul>
  );
}

/* ---------- Checklist: progress over a list of to-dos ---------- */

function CheckBox({ done, theme }: { done: boolean; theme: WidgetThemeClasses }) {
  return done ? (
    <span aria-hidden className={cn("flex size-4 shrink-0 items-center justify-center rounded-[5px]", theme.fill)}>
      <Check className={cn("size-3", theme.onFill)} strokeWidth={3} />
    </span>
  ) : (
    <span aria-hidden className="size-4 shrink-0 rounded-[5px] border-2 border-current opacity-30" />
  );
}

function ChecklistForm({ data, size, theme }: RichProps) {
  const todos = data.items.filter((item) => typeof item.done === "boolean");
  const done = data.progress ? data.progress.value : todos.filter((item) => item.done).length;
  const total = data.progress ? data.progress.max : todos.length;
  const percent = total > 0 ? Math.round((done / total) * 100) : 0;
  const shown = todos.slice(0, by(size, { small: 3, medium: 3, large: 7 }));
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      <div className="flex shrink-0 items-center gap-2">
        <div role="progressbar" aria-label="Done" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className={cn("h-2 min-w-0 flex-1 overflow-hidden rounded-full", theme.track)}>
          <div style={{ width: `${percent}%` }} className={cn("h-full rounded-full", theme.fill)} />
        </div>
        <span className="shrink-0 text-[11px] leading-4 font-semibold tabular-nums">
          {data.progress?.caption ?? `${done.toLocaleString()}/${total.toLocaleString()}`}
        </span>
      </div>
      <ul className={cn("flex min-h-0 flex-1 flex-col", size === "large" ? "gap-2.5 pt-1" : "justify-around")}>
        {shown.map((item, index) => (
          <li key={index} className="min-w-0">
            <ItemRow item={item} theme={theme} className="-mx-1 flex min-w-0 items-center gap-2 px-1 py-0.5">
              <CheckBox done={!!item.done} theme={theme} />
              <span className="sr-only">{item.done ? "Done:" : "To do:"}</span>
              <span className={cn("min-w-0 flex-1 truncate text-xs leading-4", item.done ? cn("line-through", theme.muted) : "font-medium")}>{item.title}</span>
              {item.meta && size !== "small" && <span className={cn("max-w-[35%] shrink-0 truncate text-[11px]", theme.muted)}>{item.meta}</span>}
            </ItemRow>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ---------- Inbox: counts as tinted chips, then the latest messages ---------- */

function InboxForm({ data, size, theme }: RichProps) {
  const figures = widgetFigures(data).slice(0, by(size, { small: 2, medium: 3, large: 3 }));
  const rows = data.items.slice(0, by(size, { small: 2, medium: 2, large: 5 }));
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      <ChipRow figures={figures} theme={theme} tinted />
      <ul className={cn("flex min-h-0 flex-1 flex-col", size === "large" ? "divide-y" : "justify-around", theme.divider)}>
        {rows.map((item, index) => (
          <li key={index} className="min-w-0">
            <ItemRow item={item} theme={theme} className={cn("-mx-1 flex min-w-0 items-start gap-2 px-1", size === "large" ? "py-1.5" : "py-0.5")}>
              <span aria-hidden className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", theme.fill)} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs leading-4 font-semibold">{item.title}</span>
                {item.subtitle && size !== "small" && <span className={cn("block truncate text-[11px] leading-4", theme.muted)}>{item.subtitle}</span>}
              </span>
              {item.meta && size !== "small" && <span className={cn("max-w-[30%] shrink-0 truncate text-[10px] leading-5", theme.muted)}>{item.meta}</span>}
            </ItemRow>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ---------- Headlines: news with picture tiles ---------- */

/** Fixed gradients for picture tiles. Nothing remote ever loads, so a headline can't carry data off to another site. */
const THUMBS = [
  "from-violet-500 via-fuchsia-500 to-pink-500",
  "from-sky-400 via-blue-500 to-indigo-600",
  "from-orange-400 via-rose-500 to-pink-600",
  "from-emerald-400 via-teal-500 to-cyan-600",
  "from-amber-300 via-orange-400 to-red-500",
  "from-indigo-500 via-purple-500 to-fuchsia-600",
];

function Thumb({ item, index, className }: { item: WidgetItem; index: number; className?: string }) {
  const Icon = item.icon ? WIDGET_ICON_COMPONENTS[item.icon] : WIDGET_ICON_COMPONENTS.newspaper;
  return (
    <span aria-hidden className={cn("relative flex shrink-0 items-center justify-center overflow-hidden rounded-lg bg-gradient-to-br text-white", THUMBS[index % THUMBS.length], className)}>
      <span className="absolute -top-3 -right-3 size-8 rounded-full bg-white/25 blur-sm" />
      <Icon className="relative size-1/2 max-h-6 max-w-6 drop-shadow" />
    </span>
  );
}

function HeadlineRow({ item, index, theme, compact }: { item: WidgetItem; index: number; theme: WidgetThemeClasses; compact: boolean }) {
  return (
    <ItemRow item={item} theme={theme} className="-mx-1 flex min-w-0 items-center gap-2 px-1 py-0.5">
      <Thumb item={item} index={index} className={compact ? "h-7 w-9" : "h-10 w-14"} />
      <span className="min-w-0 flex-1">
        <span className={cn("block text-xs leading-4 font-semibold", compact ? "truncate" : "line-clamp-2")}>{item.title}</span>
        {item.meta && !compact && <span className={cn("block truncate text-[10px] leading-3.5", theme.muted)}>{item.meta}</span>}
      </span>
    </ItemRow>
  );
}

/** At Medium and Large the top story gets a big picture tile, with the next ones beside or below it. */
function HeadlinesForm({ data, size, theme, illustration }: RichProps) {
  if (size === "small") {
    return (
      <ul className="flex h-full min-w-0 flex-col justify-around">
        {data.items.slice(0, 3).map((item, index) => (
          <li key={index}>
            <HeadlineRow item={item} index={index} theme={theme} compact />
          </li>
        ))}
      </ul>
    );
  }
  const [top, ...rest] = data.items;
  const feature = (
    <ItemRow item={top} theme={theme} className={cn("relative flex min-h-0 min-w-0 flex-col justify-end overflow-hidden rounded-xl bg-gradient-to-br p-2 text-white", THUMBS[0], size === "large" ? "h-2/5 shrink-0" : "h-full")}>
      {illustration ? <WidgetArt name={illustration} className="absolute -top-2 -right-2 size-20 opacity-90" /> : <span aria-hidden className="absolute -top-6 -right-6 size-20 rounded-full bg-white/25 blur-md" />}
      <span className="relative line-clamp-3 text-xs leading-4 font-bold drop-shadow-sm">{top.title}</span>
      {top.meta && <span className="relative mt-0.5 truncate text-[10px] leading-3.5 text-white/90">{top.meta}</span>}
    </ItemRow>
  );
  if (size === "medium") {
    return (
      <div className="grid h-full min-w-0 grid-cols-[minmax(0,5fr)_minmax(0,6fr)] gap-2">
        {feature}
        <ul className="flex min-w-0 flex-col justify-around">
          {rest.slice(0, 2).map((item, index) => (
            <li key={index}>
              <HeadlineRow item={item} index={index + 1} theme={theme} compact={false} />
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      {feature}
      <ul className="flex min-h-0 flex-1 flex-col justify-around">
        {rest.slice(0, 3).map((item, index) => (
          <li key={index}>
            <HeadlineRow item={item} index={index + 1} theme={theme} compact={false} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ---------- Activity: who's doing what, with a status badge ---------- */

function ActivityForm({ data, size, theme }: RichProps) {
  const rows = data.items.slice(0, by(size, { small: 3, medium: 3, large: 6 }));
  return (
    <ul className={cn("flex h-full min-w-0 flex-col", size === "large" ? "divide-y" : "justify-around", theme.divider)}>
      {rows.map((item, index) => (
        <li key={index} className="min-w-0">
          <ItemRow item={item} theme={theme} className={cn("-mx-1 flex min-w-0 items-center gap-2 px-1", size === "large" ? "py-1.5" : "py-0.5")}>
            <ItemLead item={item} theme={theme} index={index} round className={size === "small" ? "size-5 text-[10px]" : undefined} />
            <span className="min-w-0 flex-1">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="min-w-0 truncate text-xs leading-4 font-semibold">{item.title}</span>
                {size !== "small" && <StatusBadge item={item} theme={theme} />}
              </span>
              {item.subtitle && size === "large" && <span className={cn("block truncate text-[11px] leading-4", theme.muted)}>{item.subtitle}</span>}
            </span>
            {size === "small" ? (
              <span aria-label={item.status ?? undefined} className={cn("size-2 shrink-0 rounded-full", item.sentiment === "bad" ? "bg-red-500" : item.sentiment === "good" ? "bg-emerald-500" : "bg-current opacity-40")} />
            ) : (
              item.meta && <span className={cn("max-w-[30%] shrink-0 truncate text-[10px]", theme.muted)}>{item.meta}</span>
            )}
          </ItemRow>
        </li>
      ))}
    </ul>
  );
}

/* ---------- Agenda: a day's events against their times ---------- */

function AgendaForm({ data, size, theme }: RichProps) {
  const events = data.items.filter((item) => item.meta).slice(0, by(size, { small: 3, medium: 3, large: 6 }));
  const day = data.headline;
  return (
    <div className={cn("h-full min-w-0", day && size !== "small" ? "grid grid-cols-[auto_minmax(0,1fr)] gap-3" : "flex flex-col")}>
      {day && size !== "small" && (
        <div className={cn("flex w-14 flex-col items-center justify-center rounded-xl px-1 text-center", size === "large" ? "h-24 self-start" : "", inset(theme))}>
          <span className={cn("max-w-full truncate text-[10px] leading-3 font-bold uppercase", theme.mark)}>{day.label}</span>
          <span className={cn("text-2xl leading-8 font-bold tabular-nums", theme.hero)}>{day.value}</span>
          {day.delta && <span className={cn("max-w-full truncate text-[10px] leading-3 uppercase", theme.muted)}>{day.delta}</span>}
        </div>
      )}
      <ol className={cn("flex min-h-0 min-w-0 flex-1 flex-col gap-1", size === "large" ? "gap-2" : "justify-around")}>
        {events.map((item, index) => {
          const chip = chipClasses(theme, index);
          return (
            <li key={index} className="min-w-0">
              <ItemRow item={item} theme={theme} className="flex min-w-0 items-center gap-2">
                {size !== "small" && <span className={cn("w-14 shrink-0 truncate text-[10px] leading-4 tabular-nums", theme.muted)}>{item.meta}</span>}
                <span className={cn("relative flex min-w-0 flex-1 items-center overflow-hidden rounded-md py-1 pr-2 pl-2.5", chip.bg)}>
                  <span aria-hidden className={cn("absolute inset-y-0 left-0 w-1", chip.bar)} />
                  <span className="min-w-0 flex-1 truncate text-[11px] leading-4 font-semibold">{item.title}</span>
                  {size === "small" && <span className={cn("ml-1 shrink-0 text-[10px]", theme.muted)}>{item.meta}</span>}
                  {size === "large" && item.subtitle && <span className={cn("ml-2 max-w-[40%] shrink-0 truncate text-[10px]", theme.muted)}>{item.subtitle}</span>}
                </span>
              </ItemRow>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/* ---------- Forecast: the reading now, then a strip of what's next ---------- */

function ForecastForm({ data, size, theme, title, illustration, outlined }: RichProps) {
  const [figure, ...others] = widgetFigures(data);
  const cells = data.items.filter((item) => item.value).slice(0, by(size, { small: 3, medium: 5, large: 5 }));
  const Icon = WIDGET_ICON_COMPONENTS;
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      <div className="flex min-h-0 min-w-0 flex-1 items-center gap-2">
        <Hero figure={figure} max={by(size, { small: 1.75, medium: 2.25, large: 3.5 })} theme={theme} title={title} className="flex-1" />
        {illustration && <WidgetArt name={illustration} outlined={outlined} className={cn("shrink-0", by(size, { small: "size-10", medium: "size-14", large: "size-24" }))} />}
      </div>
      {size === "large" && others.length > 0 && <ChipRow figures={others.slice(0, 3)} theme={theme} />}
      <ol className={cn("grid shrink-0 gap-1 rounded-xl p-1.5", inset(theme))} style={{ gridTemplateColumns: `repeat(${cells.length}, minmax(0, 1fr))` }}>
        {cells.map((item, index) => {
          const CellIcon = item.icon ? Icon[item.icon] : null;
          return (
            <li key={index} title={`${item.meta ?? item.title}: ${item.value}`} className="flex min-w-0 flex-col items-center gap-0.5 text-center">
              <span className={cn("max-w-full truncate text-[10px] leading-3", theme.muted)}>{item.meta ?? item.title}</span>
              {CellIcon && size !== "small" && <CellIcon aria-hidden className={cn("size-4", theme.mark)} />}
              <span className="max-w-full truncate text-xs leading-4 font-bold tabular-nums">{item.value}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/* ---------- Goals: rings, dials and meters ---------- */

const share = (goal: WidgetGoal) => Math.min(goal.value / goal.max, 1);
const goalPercent = (goal: WidgetGoal) => Math.round((goal.value / goal.max) * 100);
const goalValue = (goal: WidgetGoal) => goal.display ?? goal.value.toLocaleString();

function GoalSummary({ goals }: { goals: WidgetGoal[] }) {
  return <p className="sr-only">{goals.map((goal) => `${goal.label}: ${goalValue(goal)}, ${goalPercent(goal)}% of goal`).join(". ")}</p>;
}

/** Rings inside each other, one per goal, the outer one first. */
function Rings({ goals, theme, className }: { goals: WidgetGoal[]; theme: WidgetThemeClasses; className?: string }) {
  const stroke = 9;
  return (
    <svg aria-hidden viewBox="0 0 100 100" className={cn("aspect-square -rotate-90", className)}>
      {goals.map((goal, index) => {
        const radius = 45 - index * (stroke + 2.5);
        return (
          <g key={index} className={theme.partInk[index % theme.partInk.length]}>
            <circle cx="50" cy="50" r={radius} fill="none" stroke="currentColor" strokeOpacity="0.18" strokeWidth={stroke} />
            {share(goal) > 0 && <circle cx="50" cy="50" r={radius} fill="none" stroke="currentColor" strokeWidth={stroke} strokeLinecap="round" pathLength={100} strokeDasharray={`${share(goal) * 100} 100`} />}
          </g>
        );
      })}
    </svg>
  );
}

function GoalLegend({ goals, theme, size }: { goals: WidgetGoal[]; theme: WidgetThemeClasses; size: WidgetSize }) {
  return (
    <ul className={cn("min-w-0", size === "large" ? "grid grid-cols-2 gap-2" : "flex flex-col justify-center gap-1")}>
      {goals.map((goal, index) => (
        <li key={index} className="flex min-w-0 items-center gap-1.5">
          {goal.icon ? <IconDot icon={goal.icon} className={theme.partInk[index % theme.partInk.length]} /> : <span aria-hidden className={cn("size-2 shrink-0 rounded-full", theme.parts[index % theme.parts.length])} />}
          <span className="min-w-0">
            <span className={cn("block truncate leading-4 font-bold tabular-nums", size === "large" ? "text-base" : "text-xs")}>{goalValue(goal)}</span>
            <span className={cn("block truncate text-[10px] leading-3", theme.muted)}>{goal.label}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function RingsForm({ data, size, theme }: RichProps) {
  const goals = widgetGoals(data).slice(0, size === "small" ? 3 : 4);
  if (size === "large") {
    return (
      <div className="flex h-full min-w-0 flex-col gap-3">
        <div className="flex min-h-0 flex-1 items-center justify-center">
          <Rings goals={goals} theme={theme} className="h-full max-w-full" />
        </div>
        <GoalLegend goals={goals} theme={theme} size={size} />
        <GoalSummary goals={goals} />
      </div>
    );
  }
  if (size === "small") {
    return (
      <div className="flex h-full min-w-0 items-center justify-center">
        <Rings goals={goals} theme={theme} className="h-full max-w-full" />
        <GoalSummary goals={goals} />
      </div>
    );
  }
  return (
    <div className="grid h-full min-w-0 grid-cols-[auto_minmax(0,1fr)] items-center gap-3">
      <Rings goals={goals} theme={theme} className="h-full max-h-full" />
      <GoalLegend goals={goals} theme={theme} size={size} />
      <GoalSummary goals={goals} />
    </div>
  );
}

/** Side by side, a dial for each goal with its percent inside. */
function DialsForm({ data, size, theme }: RichProps) {
  const goals = widgetGoals(data).slice(0, by(size, { small: 2, medium: 4, large: 4 }));
  const columns = size === "large" && goals.length > 2 ? 2 : goals.length;
  return (
    <ul className="grid h-full min-w-0 gap-2" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
      {goals.map((goal, index) => (
        <li key={index} className="flex min-h-0 min-w-0 flex-col items-center justify-center gap-1">
          <div role="progressbar" aria-label={goal.label} aria-valuenow={goalPercent(goal)} aria-valuemin={0} aria-valuemax={100} className="@container relative aspect-square max-h-full min-h-0 w-full max-w-24 flex-1">
            <svg aria-hidden viewBox="0 0 100 100" className={cn("absolute inset-0 size-full -rotate-90", theme.partInk[index % theme.partInk.length])}>
              <circle cx="50" cy="50" r="42" fill="none" stroke="currentColor" strokeOpacity="0.18" strokeWidth="10" />
              {share(goal) > 0 && <circle cx="50" cy="50" r="42" fill="none" stroke="currentColor" strokeWidth="10" strokeLinecap="round" pathLength={100} strokeDasharray={`${share(goal) * 100} 100`} />}
            </svg>
            <span className="absolute inset-0 flex items-center justify-center text-[22cqw] font-bold tabular-nums">{goal.display ?? `${goalPercent(goal)}%`}</span>
          </div>
          <span className={cn("max-w-full shrink-0 truncate text-[10px] leading-3 font-medium", theme.muted)}>{goal.label}</span>
        </li>
      ))}
    </ul>
  );
}

/** One labeled bar per goal, each in its own color. */
function MetersForm({ data, size, theme }: RichProps) {
  const goals = widgetGoals(data).slice(0, by(size, { small: 3, medium: 3, large: 4 }));
  return (
    <ul className={cn("flex h-full min-w-0 flex-col", size === "large" ? "gap-2" : "justify-around")}>
      {goals.map((goal, index) => {
        const chip = chipClasses(theme, index);
        return (
          <li key={index} className={cn("flex min-w-0 items-center gap-2", size === "large" && cn("rounded-xl p-2", inset(theme)))}>
            {goal.icon && size !== "small" && (
              <span aria-hidden className={cn("flex size-6 shrink-0 items-center justify-center rounded-md", chip.bg, chip.ink)}>
                <IconDot icon={goal.icon} className="size-3.5" />
              </span>
            )}
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-2 text-[11px] leading-4">
                <span className="truncate font-semibold">{goal.label}</span>
                <span className="shrink-0 font-bold tabular-nums">{goal.display ?? `${goalPercent(goal)}%`}</span>
              </div>
              <div role="progressbar" aria-label={goal.label} aria-valuenow={goalPercent(goal)} aria-valuemin={0} aria-valuemax={100} className={cn("mt-1 overflow-hidden rounded-full", size === "large" ? "h-2.5" : "h-1.5", theme.track)}>
                <div style={{ width: `${share(goal) * 100}%` }} className={cn("h-full rounded-full", theme.parts[index % theme.parts.length])} />
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/* ---------- Donut: a total split into its parts ---------- */

function Donut({ parts, theme, className, children }: { parts: WidgetData["parts"]; theme: WidgetThemeClasses; className?: string; children?: ReactNode }) {
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  let offset = 0;
  return (
    <div className={cn("@container relative aspect-square", className)}>
      <svg aria-hidden viewBox="0 0 100 100" className="absolute inset-0 size-full -rotate-90">
        {parts.map((part, index) => {
          const length = (part.value / total) * 100;
          const gap = parts.length > 1 ? Math.min(1.5, length / 3) : 0;
          const segment = (
            <circle key={index} cx="50" cy="50" r="38" fill="none" stroke="currentColor" strokeWidth="14" pathLength={100} strokeDasharray={`${Math.max(length - gap, 0.01)} ${100 - length + gap}`} strokeDashoffset={-offset} className={theme.partInk[index % theme.partInk.length]} />
          );
          offset += length;
          return segment;
        })}
      </svg>
      {children && <div className="absolute inset-[22%] flex flex-col items-center justify-center text-center">{children}</div>}
    </div>
  );
}

function DonutForm({ data, size, theme, title }: RichProps) {
  const parts = data.parts;
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  const summary = parts.map((part) => `${part.label}: ${part.display ?? `${Math.round((part.value / total) * 100)}%`}`).join(", ");
  const legend = (
    <ul className="flex min-w-0 flex-col justify-center gap-1">
      {parts.slice(0, size === "small" ? 3 : 5).map((part, index) => (
        <li key={index} className="flex min-w-0 items-center gap-1.5 text-[11px] leading-4">
          <span aria-hidden className={cn("size-2 shrink-0 rounded-full", theme.parts[index % theme.parts.length])} />
          <span className={cn("min-w-0 flex-1 truncate", theme.muted)}>{part.label}</span>
          {size !== "small" && <span className="shrink-0 font-semibold tabular-nums">{part.display ?? `${Math.round((part.value / total) * 100)}%`}</span>}
        </li>
      ))}
    </ul>
  );
  const donut = <Donut parts={parts} theme={theme} className="h-full max-h-full max-w-full" />;
  const headline = data.headline;
  return (
    <div role="img" aria-label={summary} className={cn("h-full min-w-0", size === "large" ? "flex flex-col gap-3" : "grid items-center gap-3", size !== "large" && (headline && size === "medium" ? "grid-cols-[minmax(0,5fr)_auto_minmax(0,5fr)]" : "grid-cols-[auto_minmax(0,1fr)]"))}>
      {headline && size !== "small" && <Hero figure={headline} max={size === "large" ? 3 : 1.75} theme={theme} title={title} />}
      {size === "large" ? (
        <div className="grid min-h-0 flex-1 grid-cols-[auto_minmax(0,1fr)] items-center gap-4">
          {donut}
          {legend}
        </div>
      ) : (
        <>
          {donut}
          {legend}
        </>
      )}
    </div>
  );
}

/* ---------- Digest: a briefing as stacked cards ---------- */

function DigestForm({ data, size, theme }: RichProps) {
  const figures = widgetFigures(data).slice(0, 3);
  const cards = data.items.slice(0, by(size, { small: 2, medium: 2, large: figures.length > 0 ? 3 : 4 }));
  return (
    <div className="flex h-full min-w-0 flex-col gap-1.5">
      {size === "large" && figures.length > 0 && <ChipRow figures={figures} theme={theme} tinted />}
      <ul className="flex min-h-0 flex-1 flex-col gap-1.5">
        {cards.map((item, index) => {
          const chip = chipClasses(theme, index);
          const Icon = item.icon ? WIDGET_ICON_COMPONENTS[item.icon] : null;
          return (
            <li key={index} className="min-h-0 min-w-0 flex-1">
              <ItemRow item={item} theme={theme} className={cn("flex h-full min-w-0 items-center gap-2 rounded-xl px-2", theme.rich ? "bg-current/10" : "border bg-card/70 shadow-xs")}>
                {Icon && size !== "small" && (
                  <span aria-hidden className={cn("flex size-7 shrink-0 items-center justify-center rounded-lg", chip.bg, chip.ink)}>
                    <Icon className="size-4" />
                  </span>
                )}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs leading-4 font-bold">{item.title}</span>
                  {item.subtitle && size !== "small" && <span className={cn("block truncate text-[10px] leading-3.5", theme.muted)}>{item.subtitle}</span>}
                </span>
                {item.url && <ChevronRight aria-hidden className={cn("size-3.5 shrink-0", theme.muted)} />}
              </ItemRow>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export const RICH_FORMS: Partial<Record<WidgetForm, ComponentType<RichProps>>> = {
  overview: OverviewForm,
  rows: RowsForm,
  checklist: ChecklistForm,
  inbox: InboxForm,
  headlines: HeadlinesForm,
  activity: ActivityForm,
  agenda: AgendaForm,
  forecast: ForecastForm,
  rings: RingsForm,
  dials: DialsForm,
  meters: MetersForm,
  donut: DonutForm,
  digest: DigestForm,
};
