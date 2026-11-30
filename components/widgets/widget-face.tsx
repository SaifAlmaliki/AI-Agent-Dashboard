"use client";

import { useId, type ReactNode } from "react";
import { LoaderCircle, TriangleAlert } from "lucide-react";
import { formatDistanceToNowStrict } from "date-fns";
import { AppLogo } from "@/components/apps/app-logo";
import { WidgetArt } from "@/components/widgets/widget-art";
import { WidgetFormBody } from "@/components/widgets/widget-forms";
import { cn } from "@/lib/utils";
import { DEFAULT_WIDGET_APPEARANCE, imageLayerStyle, titleStyle, widgetFrameStyle, type WidgetAppearance } from "@/lib/widgets/appearance";
import { resolveWidgetForm, type WidgetData, type WidgetDesign, type WidgetIcon, type WidgetPattern, type WidgetSize, type WidgetStyle, type WidgetTheme } from "@/lib/widgets/spec";
import { styleDecorClasses, WIDGET_ICON_COMPONENTS, widgetSkin, type WidgetThemeClasses } from "@/lib/widgets/themes";

/** Quiet background art. All of it is drawn here from fixed shapes, so nothing external loads. */
function PatternArt({ pattern, icon }: { pattern: WidgetPattern; icon: WidgetIcon }) {
  const id = useId();
  const Icon = WIDGET_ICON_COMPONENTS[icon];
  switch (pattern) {
    case "dots":
      return (
        <svg aria-hidden className="pointer-events-none absolute inset-0 size-full opacity-[0.12]">
          <defs>
            <pattern id={id} width="14" height="14" patternUnits="userSpaceOnUse">
              <circle cx="2" cy="2" r="1.2" fill="currentColor" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill={`url(#${id})`} />
        </svg>
      );
    case "rings":
      return (
        <svg aria-hidden viewBox="0 0 200 200" className="pointer-events-none absolute -top-16 -right-16 size-56 opacity-[0.14]" fill="none" stroke="currentColor">
          <circle cx="100" cy="100" r="40" strokeWidth="1.5" />
          <circle cx="100" cy="100" r="66" strokeWidth="1.5" />
          <circle cx="100" cy="100" r="92" strokeWidth="1.5" />
        </svg>
      );
    case "waves":
      return (
        <svg aria-hidden viewBox="0 0 400 120" preserveAspectRatio="none" className="pointer-events-none absolute inset-x-0 bottom-0 h-2/3 w-full opacity-[0.1]" fill="currentColor">
          <path d="M0 70 C80 30 140 110 220 70 S340 30 400 64 V120 H0 Z" />
          <path d="M0 96 C90 66 160 122 240 94 S350 70 400 92 V120 H0 Z" />
        </svg>
      );
    case "glyph":
      return <Icon aria-hidden strokeWidth={1} className="pointer-events-none absolute -right-6 -bottom-8 size-36 rotate-[-8deg] opacity-[0.1]" />;
    case "none":
      return null;
  }
}

/** What a style draws behind everything else. Glass has a dark pane over its colors, which is what keeps its text readable. */
function StyleDecor({ style, theme }: { style: WidgetStyle | null | undefined; theme: WidgetTheme }) {
  const decor = styleDecorClasses(theme);
  switch (style) {
    case "glass":
      return (
        <>
          <span aria-hidden className={cn("pointer-events-none absolute -top-16 -left-12 size-56 rounded-full blur-2xl", decor.blobs[0])} />
          <span aria-hidden className={cn("pointer-events-none absolute -right-12 -bottom-16 size-60 rounded-full blur-2xl", decor.blobs[1])} />
          <span aria-hidden className={cn("pointer-events-none absolute top-0 left-1/2 size-44 rounded-full blur-2xl", decor.blobs[2])} />
          <span aria-hidden className="pointer-events-none absolute inset-1.5 rounded-xl border border-white/25 bg-slate-950/55" />
        </>
      );
    case "neon":
      return (
        <>
          <span aria-hidden className={cn("pointer-events-none absolute -top-12 -right-10 size-36 rounded-full blur-3xl", decor.glow)} />
          <span aria-hidden className={cn("pointer-events-none absolute -bottom-14 -left-10 size-36 rounded-full blur-3xl", decor.glowAlt)} />
        </>
      );
    case "editorial":
      return <span aria-hidden className={cn("pointer-events-none absolute inset-x-0 top-0 h-1", decor.band)} />;
    default:
      return null;
  }
}

function updatedLabel(iso: string) {
  const date = new Date(iso);
  return Date.now() - date.getTime() < 60_000 ? "just now" : formatDistanceToNowStrict(date, { addSuffix: true });
}

/** How old the data is in as little room as possible. The full wording is on its tooltip. */
function updatedShort(iso: string) {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)}h`;
  return `${Math.floor(minutes / (60 * 24))}d`;
}

type WidgetStatus = { updatedAt?: string; frequency?: string | null; paused?: boolean; refreshing?: boolean; error?: string | null };

/** The card's one line about its state, and only what someone needs at a glance. */
function StatusTag({ status, size, className, showTime }: { status: WidgetStatus; size: WidgetSize; className: string; showTime: boolean }) {
  if (status.refreshing) {
    return (
      <span title="Updating" className={cn("flex shrink-0 items-center", className)}>
        <LoaderCircle aria-hidden className="size-3 animate-spin" />
        <span className="sr-only">Updating</span>
      </span>
    );
  }
  if (status.error) {
    const message = `Update failed${status.updatedAt ? `, data from ${updatedLabel(status.updatedAt)}` : ""}`;
    return (
      <span title={`${message}. ${status.error}`} className={cn("flex shrink-0 items-center gap-1 text-[11px]", className)}>
        <TriangleAlert aria-hidden className="size-3" />
        <span className={size === "small" ? "sr-only" : undefined}>Update failed</span>
      </span>
    );
  }
  if (!status.updatedAt || !showTime) return null;
  const detail = `Updated ${updatedLabel(status.updatedAt)}${status.frequency ? `. ${status.frequency}` : ""}`;
  return (
    <span title={detail} aria-label={detail} suppressHydrationWarning className={cn("shrink-0 text-[11px]", className)}>
      {status.paused ? "Paused" : updatedShort(status.updatedAt)}
    </span>
  );
}

/** Steps of one ink for shares of a whole, as rich themes do, so they read on any background the user picks. */
const INK_PARTS = [
  "bg-[color:var(--widget-ink)]",
  "bg-[color:color-mix(in_oklab,var(--widget-ink)_72%,transparent)]",
  "bg-[color:color-mix(in_oklab,var(--widget-ink)_52%,transparent)]",
  "bg-[color:color-mix(in_oklab,var(--widget-ink)_36%,transparent)]",
  "bg-[color:color-mix(in_oklab,var(--widget-ink)_22%,transparent)]",
];

const INK_PART_INK = [
  "text-[color:var(--widget-ink)]",
  "text-[color:color-mix(in_oklab,var(--widget-ink)_72%,transparent)]",
  "text-[color:color-mix(in_oklab,var(--widget-ink)_52%,transparent)]",
  "text-[color:color-mix(in_oklab,var(--widget-ink)_36%,transparent)]",
  "text-[color:color-mix(in_oklab,var(--widget-ink)_22%,transparent)]",
];

/** The theme's classes with every color following the user's ink (set on the card as --widget-ink). */
function inkSkin(base: WidgetThemeClasses): WidgetThemeClasses {
  return {
    ...base,
    muted: "text-[color:color-mix(in_oklab,var(--widget-ink)_78%,transparent)]",
    tile: "bg-[color:color-mix(in_oklab,var(--widget-ink)_14%,transparent)] text-[color:var(--widget-ink)]",
    mark: "text-[color:var(--widget-ink)]",
    track: "bg-[color:color-mix(in_oklab,var(--widget-ink)_18%,transparent)]",
    fill: "bg-[color:var(--widget-ink)]",
    hover: "hover:bg-[color:color-mix(in_oklab,var(--widget-ink)_12%,transparent)]",
    divider: "divide-[color:color-mix(in_oklab,var(--widget-ink)_16%,transparent)]",
    axis: "fill-[color:color-mix(in_oklab,var(--widget-ink)_78%,transparent)]",
    parts: base.rich ? INK_PARTS : base.parts,
    partInk: base.rich ? INK_PART_INK : base.partInk,
    // The ink inverted reads on a fill of the ink.
    onFill: "text-[color:var(--widget-ink)] invert",
    rich: true,
    hero: undefined,
  };
}

const JUSTIFY = { start: "justify-start text-left", center: "justify-center text-center", end: "justify-end text-right" } as const;

/**
 * Draws a widget from its design and data. Used on the dashboard, in the chat's strip and on the design card, so all three always
 * match. It fills its parent, whose size sets the shape. `interactive` is off in previews, where the whole card is being chosen.
 */
export function WidgetFace({
  title,
  look,
  data,
  size,
  status,
  action,
  interactive = true,
  appearance = DEFAULT_WIDGET_APPEARANCE,
  className,
}: {
  title: string;
  look: WidgetDesign;
  data: WidgetData;
  size: WidgetSize;
  status?: WidgetStatus;
  action?: ReactNode;
  interactive?: boolean;
  /** The user's restyling. Previews of designs leave it out, so they show the design as the agent made it. */
  appearance?: WidgetAppearance;
  className?: string;
}) {
  const { style: frameStyle, ink } = widgetFrameStyle(appearance);
  const base = widgetSkin(look.style, look.theme);
  const theme = ink ? inkSkin(base) : base;
  const background = appearance.background;
  const themed = background.kind === "theme";
  const Icon = WIDGET_ICON_COMPONENTS[look.icon];
  const form = resolveWidgetForm(look, data);
  const illustration = look.illustration ?? null;
  const outlined = look.style === "pop";
  // The scene form already draws its illustration large.
  const tileArt = !!illustration && !!look.style && look.style !== "classic" && look.style !== "clean" && form !== "scene";

  const iconNode = !appearance.showIcon ? null : look.logo ? (
    <AppLogo slug={look.logo} className="size-6 rounded-md border-0 p-0.5" />
  ) : tileArt ? (
    <WidgetArt name={illustration} outlined={outlined} className="size-6 shrink-0" />
  ) : form === "scene" ? null : (
    <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-md", theme.tile)}>
      <Icon aria-hidden className="size-3.5" />
    </span>
  );
  // With neither title nor icon, the header floats over the corner so the body gets the whole card.
  const bare = !appearance.showTitle && !iconNode;

  return (
    <article aria-label={title} data-widget-face="" style={frameStyle} className={cn("@container/face relative flex h-full min-w-0 flex-col overflow-hidden rounded-2xl p-3", theme.root, className)}>
      {background.kind === "image" && (
        <>
          <span aria-hidden className="pointer-events-none absolute inset-0 bg-cover bg-center" style={imageLayerStyle(background.url)} />
          <span aria-hidden className="pointer-events-none absolute inset-0 bg-black" style={{ opacity: background.dim / 100 }} />
        </>
      )}
      {themed && <StyleDecor style={look.style} theme={look.theme} />}
      {(!look.style || look.style === "classic" || look.style === "illustrated" || look.style === "pop") && <PatternArt pattern={look.pattern} icon={look.icon} />}

      <header className={cn("flex h-7 shrink-0 items-center gap-2", bare ? "absolute z-10" : "relative")} style={bare ? { top: appearance.padding, right: appearance.padding } : undefined}>
        {!bare && (
          <div className={cn("flex min-w-0 flex-1 items-center gap-2", JUSTIFY[appearance.headerAlign])}>
            {iconNode}
            {appearance.showTitle && (
              <h3 title={title} style={titleStyle(appearance)} className="min-w-0 truncate text-[13px]">
                {title}
              </h3>
            )}
          </div>
        )}
        {status && <StatusTag status={status} size={size} className={theme.muted} showTime={appearance.showUpdated} />}
        {action}
      </header>

      <div className={cn("relative min-h-0 flex-1", !bare && "mt-1.5")}>
        {form ? <WidgetFormBody form={form} data={data} size={size} theme={theme} title={title} interactive={interactive} illustration={illustration} outlined={outlined} /> : <p className={cn("flex h-full items-center justify-center text-xs", theme.muted)}>Waiting for data</p>}
      </div>
    </article>
  );
}
