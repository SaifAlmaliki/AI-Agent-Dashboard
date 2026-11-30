"use client";

import type { CSSProperties } from "react";
import { WidgetArt } from "@/components/widgets/widget-art";
import { WidgetChart } from "@/components/widgets/widget-chart";
import { RICH_FORMS } from "@/components/widgets/widget-forms-rich";
import { BigValue, ChipRow, DeltaPill, DIRECTION_ICON, ItemRow } from "@/components/widgets/widget-parts";
import { cn } from "@/lib/utils";
import { widgetFigures, type WidgetData, type WidgetFigure, type WidgetForm, type WidgetIllustration, type WidgetSize } from "@/lib/widgets/spec";
import { chipClasses, WIDGET_ICON_COMPONENTS, type WidgetThemeClasses } from "@/lib/widgets/themes";

type Part = WidgetData["parts"][number];
export type WidgetFormProps = { form: WidgetForm; data: WidgetData; size: WidgetSize; theme: WidgetThemeClasses; title: string; interactive: boolean; illustration: WidgetIllustration | null; outlined: boolean };
export type Shared = Omit<WidgetFormProps, "form" | "illustration" | "outlined">;

/** A figure's label, unless the card's title already says the same thing. In a narrow box the change matters more, so it gets the room. */
function FigureLabel({ figure, title, theme }: { figure: WidgetFigure; title: string; theme: WidgetThemeClasses }) {
  if (figure.label.trim().toLowerCase() === title.trim().toLowerCase()) return null;
  return <span className={cn("min-w-0 truncate text-[11px] leading-4", theme.muted)}>{figure.label}</span>;
}

/** A value with its change as a pill, and its label on a quiet line below. */
export function Figure({ figure, title, max, theme }: { figure: WidgetFigure; title: string; max: number; theme: WidgetThemeClasses }) {
  return (
    <div className="min-w-0 shrink-0">
      <div className="flex min-w-0 items-start justify-between gap-2">
        <div className="@container min-w-0 flex-1">
          <BigValue value={figure.value} max={max} theme={theme} />
        </div>
        <DeltaPill change={figure} theme={theme} className="mt-0.5 max-w-[45%]" />
      </div>
      <div className="mt-1 flex h-4 min-w-0 items-center">
        <FigureLabel figure={figure} title={title} theme={theme} />
      </div>
    </div>
  );
}

function StatRow({ figures, theme }: { figures: WidgetFigure[]; theme: WidgetThemeClasses }) {
  if (figures.length === 0) return null;
  return (
    <dl className="grid shrink-0 gap-2" style={{ gridTemplateColumns: `repeat(${figures.length}, minmax(0, 1fr))` }}>
      {figures.map((figure) => (
        <div key={figure.label} className="min-w-0">
          <dd title={figure.value} className="truncate text-sm leading-5 font-semibold">
            {figure.value}
          </dd>
          <dt className={cn("truncate text-[11px] leading-4", theme.muted)}>{figure.label}</dt>
        </div>
      ))}
    </dl>
  );
}

/** Every value for screen readers, where the picture only shows the shape. */
function SeriesTable({ series }: { series: NonNullable<WidgetData["series"]> }) {
  return (
    <table className="sr-only">
      <caption>{series.label}</caption>
      <tbody>
        {series.points.map((point, index) => (
          <tr key={index}>
            <th scope="row">{point.label}</th>
            <td>{point.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The figure a chart leads with. Without one, the latest point is the number that matters. */
function seriesFigure(data: WidgetData): WidgetFigure {
  const [figure] = widgetFigures(data);
  if (figure) return figure;
  const points = data.series?.points ?? [];
  return { label: data.series?.label ?? "", value: (points[points.length - 1]?.value ?? 0).toLocaleString(), delta: null, direction: null, sentiment: null };
}

function NumberForm({ data, size, theme, title }: Shared) {
  const [figure, ...others] = widgetFigures(data);
  return (
    <div className="flex h-full min-w-0 flex-col gap-3">
      <div className="flex min-h-0 flex-1 flex-col justify-center">
        <Figure figure={figure} title={title} max={{ small: 3.25, medium: 4.5, large: 6.5 }[size]} theme={theme} />
      </div>
      {size === "large" && <ChipRow figures={others.slice(0, 3)} theme={theme} tinted />}
    </div>
  );
}

/** A value below this share of its peak range reads as a line, since an area from zero would look flat. */
const LINE_RANGE_LIMIT = 0.3;

function chartShape(points: { value: number }[]) {
  const values = points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  return low > 0 && (high - low) / high < LINE_RANGE_LIMIT ? "line" : "area";
}

/** The chart runs to the card's edges, under its number. */
function TrendForm({ data, size, theme, title, interactive }: Shared) {
  const series = data.series!;
  const [, ...others] = widgetFigures(data);
  const chips = size === "large" ? others.slice(0, 3) : [];
  return (
    <div className="flex h-full min-w-0 flex-col">
      <Figure figure={seriesFigure(data)} title={title} max={{ small: 1.75, medium: 2.25, large: 3 }[size]} theme={theme} />
      <div className={cn("min-h-0 flex-1", chips.length > 0 ? "-mx-1 my-1" : "-mx-3 -mb-3")}>
        <WidgetChart series={series} form={chartShape(series.points)} size={size} theme={theme} interactive={interactive} bleed />
      </div>
      <ChipRow figures={chips} theme={theme} />
    </div>
  );
}

/** At Medium the number sits beside the columns, which rise from the card's floor; otherwise it's above them. */
function BarsForm({ data, size, theme, title, interactive }: Shared) {
  const beside = size === "medium";
  return (
    <div className={cn("h-full min-w-0", beside ? "grid grid-cols-[2fr_3fr] gap-3" : "flex flex-col gap-1")}>
      <div className={cn("flex min-w-0 flex-col", beside && "justify-center")}>
        <Figure figure={seriesFigure(data)} title={title} max={{ small: 1.75, medium: 2.5, large: 3.5 }[size]} theme={theme} />
      </div>
      <div className={cn("min-h-0 min-w-0", beside ? "-mb-3 h-[calc(100%+0.75rem)]" : "-mb-3 flex-1")}>
        <WidgetChart series={data.series!} form="bars" size={size} theme={theme} interactive={interactive} />
      </div>
    </div>
  );
}

const HEAT_GRID: Record<WidgetSize, { cells: number; columns: number }> = { small: { cells: 14, columns: 7 }, medium: { cells: 28, columns: 14 }, large: { cells: 35, columns: 7 } };
/** One hue, more is stronger. Five steps can be told apart, and each cell's value is on its tooltip and in the table. */
const HEAT_STEPS = [0.16, 0.32, 0.5, 0.72, 1];

function HeatForm({ data, size, theme, title }: Shared) {
  const series = data.series!;
  const { cells, columns } = HEAT_GRID[size];
  const shown = series.points.slice(-cells);
  const values = shown.map((point) => point.value);
  const low = Math.min(...values);
  const range = Math.max(...values) - low;
  const shownColumns = Math.min(columns, shown.length);
  const grid: CSSProperties = { gridTemplateColumns: `repeat(${shownColumns}, minmax(0, 1fr))`, gridTemplateRows: `repeat(${Math.ceil(shown.length / shownColumns)}, minmax(0, 1fr))` };
  const figure = seriesFigure(data);
  if (size === "medium") {
    return (
      <div className="grid h-full min-w-0 grid-cols-[minmax(0,2fr)_minmax(0,5fr)] gap-3">
        <div className="@container flex min-w-0 flex-col items-center justify-center rounded-2xl bg-current/[0.06] p-2 text-center">
          <BigValue value={figure.value} max={2.5} theme={theme} className={theme.mark} />
          <p className={cn("mt-1 max-w-full truncate text-[11px] leading-4", theme.muted)}>{figure.label}</p>
        </div>
        <div aria-hidden style={grid} className="grid min-h-0 gap-1">
          {shown.map((point, index) => {
            const step = range > 0 ? Math.min(Math.floor(((point.value - low) / range) * HEAT_STEPS.length), HEAT_STEPS.length - 1) : 2;
            return <span key={index} title={`${point.label}: ${point.value.toLocaleString()}`} style={{ opacity: HEAT_STEPS[step] }} className={cn("rounded-[5px]", theme.fill)} />;
          })}
        </div>
        <SeriesTable series={series} />
      </div>
    );
  }
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      <Figure figure={figure} title={title} max={{ small: 1.75, medium: 2, large: 3 }[size]} theme={theme} />
      <div aria-hidden style={grid} className="grid min-h-0 flex-1 gap-1">
        {shown.map((point, index) => {
          const step = range > 0 ? Math.min(Math.floor(((point.value - low) / range) * HEAT_STEPS.length), HEAT_STEPS.length - 1) : 2;
          return <span key={index} title={`${point.label}: ${point.value.toLocaleString()}`} style={{ opacity: HEAT_STEPS[step] }} className={cn("rounded-sm", theme.fill)} />;
        })}
      </div>
      <SeriesTable series={series} />
    </div>
  );
}

const percentOf = (progress: NonNullable<WidgetData["progress"]>) => Math.round((progress.value / progress.max) * 100);

function GaugeForm({ data, size, theme, title }: Shared) {
  const progress = data.progress!;
  const percent = percentOf(progress);
  const others = widgetFigures(data).slice(0, size === "large" ? 4 : 2);
  const showLabel = progress.label.trim().toLowerCase() !== title.trim().toLowerCase();
  const gauge = (
    <div role="progressbar" aria-label={progress.label} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="relative mx-auto aspect-120/68 max-h-full w-full max-w-full min-w-0">
      <svg aria-hidden viewBox="0 0 120 68" className={cn("absolute inset-0 size-full", theme.mark)} fill="none" stroke="currentColor" strokeWidth="10" strokeLinecap="round">
        <path d="M8 62 A52 52 0 0 1 112 62" strokeOpacity="0.2" />
        {percent > 0 && <path d="M8 62 A52 52 0 0 1 112 62" pathLength={100} strokeDasharray={`${percent} 100`} />}
      </svg>
      <div className="@container absolute inset-x-[24%] bottom-0 text-center">
        <BigValue value={progress.caption ?? `${percent}%`} max={size === "large" ? 3.25 : 2} theme={theme} />
      </div>
    </div>
  );
  if (size === "medium" && others.length > 0) {
    return (
      <div className="grid h-full min-w-0 grid-cols-[3fr_2fr] items-center gap-3">
        {gauge}
        <div className="flex min-w-0 flex-col gap-2">
          <StatList figures={others} theme={theme} />
        </div>
      </div>
    );
  }
  return (
    <div className="flex h-full min-w-0 flex-col items-center justify-center gap-1.5">
      <div className="flex min-h-0 w-full flex-1 items-center justify-center">{gauge}</div>
      {showLabel && <p className={cn("max-w-full shrink-0 truncate text-[11px] leading-4", theme.muted)}>{progress.label}</p>}
      {size === "large" && (
        <div className="mt-2 w-full">
          <StatRow figures={others} theme={theme} />
        </div>
      )}
    </div>
  );
}

function StatList({ figures, theme }: { figures: WidgetFigure[]; theme: WidgetThemeClasses }) {
  return figures.map((figure) => (
    <div key={figure.label} className="min-w-0">
      <p title={figure.value} className="truncate text-sm leading-5 font-semibold">
        {figure.value}
      </p>
      <p className={cn("truncate text-[11px] leading-4", theme.muted)}>{figure.label}</p>
    </div>
  ));
}

/** A whole-number goal gets one square each, such as 7 of 12 tasks. Anything else is out of 100, or 50 where that's too fine to see. */
function waffleCells(max: number, size: WidgetSize) {
  if (Number.isInteger(max) && max >= 2 && max <= 50) return max;
  return size === "small" ? 50 : 100;
}

function WaffleForm({ data, size, theme }: Shared) {
  const progress = data.progress!;
  const percent = percentOf(progress);
  const cells = waffleCells(progress.max, size);
  const filled = Math.round((progress.value / progress.max) * cells);
  // Medium is wide, so its grid can be too. The others have about as much height as width.
  const columns = size === "medium" ? Math.min(cells, cells <= 30 ? Math.ceil(cells / 2) : 10) : size === "small" ? Math.min(cells, 10) : Math.ceil(Math.sqrt(cells));
  const rows = Math.ceil(cells / columns);
  return (
    <div className={cn("h-full min-w-0", size === "medium" ? "grid grid-cols-[2fr_3fr] items-center gap-3" : "flex flex-col gap-2")}>
      <div className="@container min-w-0 shrink-0">
        <BigValue value={progress.caption ?? `${percent}%`} max={{ small: 2, medium: 3, large: 3.5 }[size]} theme={theme} />
        <p className={cn("mt-1 truncate text-[11px] leading-4", theme.muted)}>{progress.label}</p>
      </div>
      {/* SVG keeps the cells square at any card size. */}
      <svg role="progressbar" aria-label={progress.label} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} viewBox={`0 0 ${columns} ${rows}`} className={cn("min-h-0 min-w-0", size === "medium" ? "size-full" : "w-full flex-1", theme.mark)}>
        {Array.from({ length: cells }, (_, index) => (
          <rect key={index} x={(index % columns) + 0.08} y={Math.floor(index / columns) + 0.08} width="0.84" height="0.84" rx="0.2" fill="currentColor" fillOpacity={index < filled ? 1 : 0.2} />
        ))}
      </svg>
    </div>
  );
}

const printedPart = (part: Part, total: number) => part.display ?? `${Math.round((part.value / total) * 100)}%`;

const RANKING_ROWS: Record<WidgetSize, number> = { small: 3, medium: 4, large: 5 };

/** Parts on one baseline and largest first, which compares them more exactly than slices do. "Other" stays last, since it isn't one thing. */
function RankingForm({ data, size, theme }: Shared) {
  const total = data.parts.reduce((sum, part) => sum + part.value, 0);
  const ranked = [...data.parts].sort((a, b) => (a.label === "Other" ? 1 : b.label === "Other" ? -1 : b.value - a.value)).slice(0, RANKING_ROWS[size]);
  const peak = Math.max(...ranked.map((part) => part.value));
  return (
    <ul className={cn("flex h-full min-w-0 flex-col justify-center", size === "large" ? "gap-4" : "gap-1.5")}>
      {ranked.map((part) => (
        <li key={part.label} className="min-w-0">
          <div className="flex items-baseline justify-between gap-2 text-[11px] leading-4">
            <span className={cn("truncate", theme.muted)}>{part.label}</span>
            <span className="shrink-0 font-semibold">{printedPart(part, total)}</span>
          </div>
          <div className={cn("mt-0.5 overflow-hidden rounded-full", size === "large" ? "h-3" : "h-1.5", theme.track)}>
            <div style={{ width: `${(part.value / peak) * 100}%` }} className={cn("h-full rounded-full", theme.fill)} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One tall bar that fills the card. Its values are in the legend, because no one text color reads on all its colors. */
function SplitForm({ data, size, theme }: Shared) {
  const total = data.parts.reduce((sum, part) => sum + part.value, 0);
  const summary = data.parts.map((part) => `${part.label}: ${printedPart(part, total)}`).join(", ");
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      <div role="img" aria-label={summary} title={summary} className="flex min-h-0 flex-1 gap-0.5 overflow-hidden rounded-lg">
        {data.parts.map((part, index) => (
          <div key={part.label} className={theme.parts[index % theme.parts.length]} style={{ flexGrow: part.value, flexBasis: 0 }} />
        ))}
      </div>
      <ul className={cn("shrink-0", size === "large" ? "flex flex-col" : "flex max-h-10 flex-wrap gap-x-2.5 overflow-hidden")}>
        {data.parts.map((part, index) => (
          <li key={part.label} className={cn("flex h-5 min-w-0 items-center gap-1.5 text-[11px]", size !== "large" && "shrink-0")}>
            <span aria-hidden className={cn("size-2 shrink-0 rounded-full", theme.parts[index % theme.parts.length])} />
            <span className={cn("truncate", theme.muted)}>{part.label}</span>
            {size !== "small" && <span className={cn("shrink-0 font-semibold", size === "large" && "ml-auto")}>{printedPart(part, total)}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

const TILE_COUNT: Record<WidgetSize, number> = { small: 2, medium: 4, large: 6 };

/** Several numbers that stand on their own, with no chart. */
function TilesForm({ data, size, theme }: Shared) {
  const figures = widgetFigures(data).slice(0, TILE_COUNT[size]);
  const columns = size === "small" ? 1 : size === "large" ? 2 : figures.length;
  const rows = Math.ceil(figures.length / columns);
  return (
    <dl style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }} className="grid h-full min-w-0 gap-1.5">
      {figures.map((figure, index) => {
        const Icon = figure.direction ? DIRECTION_ICON[figure.direction] : null;
        return (
          <div key={figure.label} className={cn("flex min-w-0 flex-col justify-end gap-1 rounded-xl p-2", theme.rich ? "bg-current/10" : chipClasses(theme, index).bg, size === "large" && figures.length % 2 === 1 && index === 0 && "col-span-2")}>
            <dt className={cn("flex min-w-0 items-center justify-between gap-1 text-[11px] leading-4", theme.muted)}>
              <span className="truncate">{figure.label}</span>
              {Icon && <Icon aria-label={figure.delta ?? undefined} className="size-3 shrink-0" />}
            </dt>
            <dd className="@container min-w-0">
              <BigValue value={figure.value} max={{ small: 1.5, medium: 1.625, large: 2.25 }[size]} theme={theme} />
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

const FEED_ROWS: Record<WidgetSize, number> = { small: 3, medium: 4, large: 7 };

function FeedForm({ data, size, theme }: Shared) {
  return (
    <ol className={cn("flex h-full min-w-0 flex-col justify-center", size === "large" && "divide-y", size === "large" && theme.divider)}>
      {data.items.slice(0, FEED_ROWS[size]).map((item, index) => {
        const Icon = item.icon ? WIDGET_ICON_COMPONENTS[item.icon] : null;
        return (
          <li key={index} className="min-w-0">
            <ItemRow item={item} theme={theme} className={cn("-mx-1 flex items-center gap-2 px-1", size === "large" ? "h-11" : "h-7")}>
              {Icon ? <Icon aria-hidden className={cn("size-3.5 shrink-0", theme.mark)} /> : <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", theme.fill)} />}
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs leading-4 font-medium">{item.title}</span>
                {size === "large" && item.subtitle && <span className={cn("block truncate text-[11px] leading-4", theme.muted)}>{item.subtitle}</span>}
              </span>
              {item.meta && size !== "small" && <span className={cn("max-w-[35%] shrink-0 truncate text-[11px]", theme.muted)}>{item.meta}</span>}
            </ItemRow>
          </li>
        );
      })}
    </ol>
  );
}

/** Top items as big ranks: side by side at Medium, stacked where the card is narrow, and with the winner drawn larger at Large. */
function PodiumForm({ data, size, theme }: Shared) {
  if (size === "medium") {
    const top = data.items.slice(0, 3);
    return (
      <ol style={{ gridTemplateColumns: `repeat(${top.length}, minmax(0, 1fr))` }} className="grid h-full min-w-0 gap-1.5">
        {top.map((item, index) => (
          <li key={index} className="min-w-0">
            <ItemRow item={item} theme={theme} className="flex h-full min-w-0 flex-col gap-1 rounded-xl bg-current/10 p-2">
              <span className={cn("text-3xl leading-none font-black", theme.hero)}>{index + 1}</span>
              <span className="line-clamp-3 text-xs leading-4 font-medium">{item.title}</span>
              {item.meta && <span className={cn("mt-auto truncate text-[11px] leading-4", theme.muted)}>{item.meta}</span>}
            </ItemRow>
          </li>
        ))}
      </ol>
    );
  }
  const [first, ...rest] = data.items.slice(0, size === "large" ? 6 : 3);
  return (
    <ol className={cn("flex h-full min-w-0 flex-col", size === "large" ? "gap-2" : "justify-center gap-1")}>
      <li className="min-w-0">
        <ItemRow item={first} theme={theme} className={cn("flex min-w-0 items-center gap-2 rounded-xl bg-current/10", size === "large" ? "p-3" : "p-1.5")}>
          <span className={cn("shrink-0 leading-none font-black", size === "large" ? "text-6xl" : "text-xl", theme.hero)}>1</span>
          <span className={cn("min-w-0 font-semibold", size === "large" ? "line-clamp-3 text-base leading-5" : "truncate text-xs leading-4")}>{first.title}</span>
        </ItemRow>
      </li>
      {rest.map((item, index) => (
        <li key={index} className="min-w-0">
          <ItemRow item={item} theme={theme} className={cn("flex min-w-0 items-center gap-2 px-1.5", size === "large" ? "h-9" : "h-7")}>
            <span className={cn("w-5 shrink-0 text-center font-bold", size === "large" ? "text-lg" : "text-sm", theme.mark)}>{index + 2}</span>
            <span className="min-w-0 flex-1 truncate text-xs leading-4 font-medium">{item.title}</span>
            {item.meta && size === "large" && <span className={cn("max-w-[35%] shrink-0 truncate text-[11px]", theme.muted)}>{item.meta}</span>}
          </ItemRow>
        </li>
      ))}
    </ol>
  );
}

const TIMELINE_STOPS: Record<WidgetSize, number> = { small: 3, medium: 3, large: 6 };

/** Events in order on a rail that runs across a wide card and down a narrow or tall one. */
function TimelineForm({ data, size, theme }: Shared) {
  const stops = data.items.slice(0, TIMELINE_STOPS[size]);
  if (size === "medium") {
    return (
      <ol style={{ gridTemplateColumns: `repeat(${stops.length}, minmax(0, 1fr))` }} className="grid h-full min-w-0 content-center gap-x-2">
        {stops.map((item, index) => (
          <li key={index} className="min-w-0">
            <p className={cn("h-4 truncate text-[11px] leading-4 font-semibold", theme.muted)}>{item.meta}</p>
            <div aria-hidden className="relative my-2 flex h-3 items-center">
              <span className={cn("absolute -right-2 left-0 h-0.5", index < stops.length - 1 ? theme.track : "right-0")} />
              <span className={cn("relative size-3 rounded-full", theme.fill)} />
            </div>
            <ItemRow item={item} theme={theme} className="block">
              <span className="line-clamp-3 text-xs leading-4 font-medium">{item.title}</span>
            </ItemRow>
          </li>
        ))}
      </ol>
    );
  }
  return (
    <ol className="flex h-full min-w-0 flex-col justify-center">
      {stops.map((item, index) => (
        <li key={index} className={cn("flex min-w-0 gap-2.5", size === "large" ? "min-h-0 flex-1" : "h-9")}>
          <div aria-hidden className="flex w-3 shrink-0 flex-col items-center">
            <span className={cn("mt-0.5 size-3 shrink-0 rounded-full", theme.fill)} />
            {index < stops.length - 1 && <span className={cn("w-0.5 flex-1", theme.track)} />}
          </div>
          <ItemRow item={item} theme={theme} className="block min-w-0 flex-1">
            <span className="block truncate text-xs leading-4 font-medium">{item.title}</span>
            {item.meta && <span className={cn("block truncate text-[11px] leading-4", theme.muted)}>{item.meta}</span>}
          </ItemRow>
        </li>
      ))}
    </ol>
  );
}

/** A large picture with the one number that matters. */
function SceneForm({ data, size, theme, title, illustration, outlined }: Shared & { illustration: WidgetIllustration; outlined: boolean }) {
  const [figure, ...others] = widgetFigures(data);
  const value = <Figure figure={figure} title={title} max={{ small: 1.75, medium: 3, large: 4 }[size]} theme={theme} />;
  if (size === "medium") {
    return (
      <div className="grid h-full min-w-0 grid-cols-[2fr_3fr] items-center gap-3">
        <WidgetArt name={illustration} outlined={outlined} className="mx-auto size-full max-h-full min-h-0" />
        {value}
      </div>
    );
  }
  return (
    <div className="flex h-full min-w-0 flex-col gap-2">
      <div className="flex min-h-0 flex-1 items-center justify-center">
        <WidgetArt name={illustration} outlined={outlined} className="size-full max-h-full" />
      </div>
      {value}
      {size === "large" && <ChipRow figures={others.slice(0, 3)} theme={theme} />}
    </div>
  );
}

/** Draws a form. The caller has checked that the data can fill it. */
export function WidgetFormBody({ form, illustration, outlined, ...shared }: WidgetFormProps) {
  const Rich = RICH_FORMS[form as keyof typeof RICH_FORMS];
  if (Rich) return <Rich {...shared} illustration={illustration} outlined={outlined} />;
  switch (form) {
    case "number":
      return <NumberForm {...shared} />;
    case "trend":
      return <TrendForm {...shared} />;
    case "bars":
      return <BarsForm {...shared} />;
    case "heat":
      return <HeatForm {...shared} />;
    case "gauge":
      return <GaugeForm {...shared} />;
    case "waffle":
      return <WaffleForm {...shared} />;
    case "ranking":
      return <RankingForm {...shared} />;
    case "split":
      return <SplitForm {...shared} />;
    case "tiles":
      return <TilesForm {...shared} />;
    case "feed":
      return <FeedForm {...shared} />;
    case "podium":
      return <PodiumForm {...shared} />;
    case "timeline":
      return <TimelineForm {...shared} />;
    case "scene":
      return illustration ? <SceneForm {...shared} illustration={illustration} outlined={outlined} /> : <NumberForm {...shared} />;
    default:
      return <NumberForm {...shared} />;
  }
}
