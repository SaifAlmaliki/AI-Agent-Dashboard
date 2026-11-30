import type { CSSProperties } from "react";
import { z } from "zod";

/**
 * How the user restyled a widget or a dashboard, shared by the server and the browser. Unlike a design, this comes from the
 * user, not a model, so it may hold colors and an image link. Every value is checked here, and colors only ever reach CSS
 * as validated hex, so nothing the user types can add other CSS.
 */

const HEX = /^#[0-9a-f]{6}$/i;
const hex = z.string().regex(HEX);

/** Only https images, so a page served over https never loads mixed content. */
export function isImageUrl(value: string): boolean {
  try {
    return new URL(value).protocol === "https:";
  } catch {
    return false;
  }
}

export const backgroundSchema = z.discriminatedUnion("kind", [
  /** The widget's theme, or the app's plain background on a dashboard. */
  z.object({ kind: z.literal("theme") }),
  z.object({ kind: z.literal("solid"), color: hex }),
  z.object({ kind: z.literal("gradient"), from: hex, to: hex, angle: z.number().int().min(0).max(360) }),
  /** `dim` darkens the picture, in percent, so text on it stays readable. */
  z.object({ kind: z.literal("image"), url: z.string().max(2048).refine(isImageUrl), dim: z.number().int().min(0).max(85) }),
]);
export type Background = z.infer<typeof backgroundSchema>;
export type BackgroundKind = Background["kind"];

export const WIDGET_SHADOWS = ["theme", "none", "soft", "medium", "large", "floating"] as const;
export type WidgetShadow = (typeof WIDGET_SHADOWS)[number];
export const SHADOW_LABELS: Record<WidgetShadow, string> = { theme: "Default", none: "None", soft: "Soft", medium: "Medium", large: "Large", floating: "Float" };
const SHADOW_CSS: Record<Exclude<WidgetShadow, "theme">, string> = {
  none: "none",
  soft: "0 1px 2px rgb(15 23 42 / 0.06), 0 2px 6px rgb(15 23 42 / 0.06)",
  medium: "0 4px 10px -2px rgb(15 23 42 / 0.12), 0 2px 4px -2px rgb(15 23 42 / 0.08)",
  large: "0 14px 28px -8px rgb(15 23 42 / 0.22), 0 6px 10px -6px rgb(15 23 42 / 0.12)",
  floating: "0 28px 56px -16px rgb(15 23 42 / 0.35), 0 10px 20px -10px rgb(15 23 42 / 0.2)",
};

export const FONT_FAMILIES = ["sans", "serif", "mono"] as const;
export type FontFamily = (typeof FONT_FAMILIES)[number];
const FONT_CSS: Record<FontFamily, string | undefined> = {
  sans: undefined,
  serif: 'ui-serif, Georgia, Cambria, "Times New Roman", serif',
  mono: "var(--font-geist-mono), ui-monospace, monospace",
};

export const TITLE_WEIGHTS = ["medium", "semibold", "bold", "extrabold"] as const;
export type TitleWeight = (typeof TITLE_WEIGHTS)[number];
const WEIGHT_CSS: Record<TitleWeight, number> = { medium: 500, semibold: 600, bold: 700, extrabold: 800 };

export const ALIGNMENTS = ["start", "center", "end"] as const;
export type Alignment = (typeof ALIGNMENTS)[number];

/** Each field has a default, so a saved appearance missing a newer field still reads, and a partial one fills in. */
export const widgetAppearanceSchema = z.object({
  background: backgroundSchema.default({ kind: "theme" }),
  /** Null picks a readable color for the background, or keeps the theme's on its own background. */
  textColor: hex.nullable().default(null),
  radius: z.number().int().min(0).max(32).default(16),
  shadow: z.enum(WIDGET_SHADOWS).default("theme"),
  /** Null keeps the theme's border. */
  borderWidth: z.number().int().min(0).max(4).nullable().default(null),
  borderColor: hex.nullable().default(null),
  padding: z.number().int().min(4).max(28).default(12),
  headerAlign: z.enum(ALIGNMENTS).default("start"),
  fontScale: z.number().min(0.8).max(1.4).default(1),
  fontFamily: z.enum(FONT_FAMILIES).default("sans"),
  titleWeight: z.enum(TITLE_WEIGHTS).default("semibold"),
  titleItalic: z.boolean().default(false),
  titleUppercase: z.boolean().default(false),
  showTitle: z.boolean().default(true),
  showIcon: z.boolean().default(true),
  showUpdated: z.boolean().default(true),
});
export type WidgetAppearance = z.infer<typeof widgetAppearanceSchema>;
export const DEFAULT_WIDGET_APPEARANCE: WidgetAppearance = widgetAppearanceSchema.parse({});

/** What a saved column holds, read leniently: anything that no longer validates falls back to the default. */
export function readWidgetAppearance(raw: unknown): WidgetAppearance {
  const parsed = widgetAppearanceSchema.safeParse(raw ?? {});
  return parsed.success ? parsed.data : DEFAULT_WIDGET_APPEARANCE;
}

export const isDefaultAppearance = (appearance: WidgetAppearance) => JSON.stringify(appearance) === JSON.stringify(DEFAULT_WIDGET_APPEARANCE);

export const DASHBOARD_PATTERNS = ["none", "dots", "grid"] as const;
export type DashboardPattern = (typeof DASHBOARD_PATTERNS)[number];

export const dashboardAppearanceSchema = z.object({
  background: backgroundSchema.default({ kind: "theme" }),
  pattern: z.enum(DASHBOARD_PATTERNS).default("none"),
  /** On, widgets float up to fill gaps. Off, they stay exactly where they're dropped. */
  compact: z.boolean().default(true),
});
export type DashboardAppearance = z.infer<typeof dashboardAppearanceSchema>;
export const DEFAULT_DASHBOARD_APPEARANCE: DashboardAppearance = dashboardAppearanceSchema.parse({});

export function readDashboardAppearance(raw: unknown): DashboardAppearance {
  const parsed = dashboardAppearanceSchema.safeParse(raw ?? {});
  return parsed.success ? parsed.data : DEFAULT_DASHBOARD_APPEARANCE;
}

/* ── Presets ─────────────────────────────────────────────────── */

export const SOLID_PRESETS = ["#ffffff", "#f8fafc", "#0f172a", "#1e293b", "#2563eb", "#7c3aed", "#db2777", "#dc2626", "#ea580c", "#facc15", "#16a34a", "#0d9488"];

export const GRADIENT_PRESETS: { name: string; from: string; to: string; angle: number }[] = [
  { name: "Ocean", from: "#1d4ed8", to: "#0891b2", angle: 135 },
  { name: "Sunset", from: "#f97316", to: "#db2777", angle: 135 },
  { name: "Aurora", from: "#7c3aed", to: "#2dd4bf", angle: 135 },
  { name: "Night", from: "#0f172a", to: "#4338ca", angle: 160 },
  { name: "Mint", from: "#d1fae5", to: "#bae6fd", angle: 135 },
  { name: "Peach", from: "#fed7aa", to: "#fbcfe8", angle: 135 },
  { name: "Forest", from: "#064e3b", to: "#65a30d", angle: 135 },
  { name: "Ember", from: "#7f1d1d", to: "#f59e0b", angle: 135 },
  { name: "Lavender", from: "#ede9fe", to: "#e0e7ff", angle: 180 },
  { name: "Steel", from: "#334155", to: "#94a3b8", angle: 135 },
];

export const TEXT_PRESETS = ["#ffffff", "#f1f5f9", "#0f172a", "#334155", "#1d4ed8", "#7c3aed", "#be123c", "#15803d"];

/* ── Color helpers ───────────────────────────────────────────── */

function luminance(color: string): number {
  const [r, g, b] = [1, 3, 5].map((start) => {
    const channel = parseInt(color.slice(start, start + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

const contrast = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
const LIGHT_INK = "#ffffff";
const DARK_INK = "#0f172a";

/** The ink that reads best on a color. */
export function inkFor(color: string): string {
  const lum = luminance(color);
  return contrast(lum, 1) >= contrast(lum, luminance(DARK_INK)) ? LIGHT_INK : DARK_INK;
}

/** The text color a background needs, or null when the theme's own colors already fit it. */
export function autoInk(background: Background): string | null {
  switch (background.kind) {
    case "theme":
      return null;
    case "solid":
      return inkFor(background.color);
    case "gradient": {
      // Judge both ends and pick what reads on the worse one.
      const [a, b] = [luminance(background.from), luminance(background.to)];
      const light = Math.min(contrast(a, 1), contrast(b, 1));
      const dark = Math.min(contrast(a, luminance(DARK_INK)), contrast(b, luminance(DARK_INK)));
      return light >= dark ? LIGHT_INK : DARK_INK;
    }
    case "image":
      // A photo's brightness isn't known, so text goes white and the dim keeps it readable.
      return LIGHT_INK;
  }
}

/** CSS for a background. An image is drawn as its own layer instead, under a dimming layer, so it's not here. */
export function backgroundStyle(background: Background): CSSProperties {
  switch (background.kind) {
    case "solid":
      return { background: background.color };
    case "gradient":
      return { background: `linear-gradient(${background.angle}deg, ${background.from}, ${background.to})` };
    case "image":
      return { background: "#0f172a" };
    case "theme":
      return {};
  }
}

/** The image layer's style. JSON quoting escapes anything in the link that could end the CSS string. */
export const imageLayerStyle = (url: string): CSSProperties => ({ backgroundImage: `url(${JSON.stringify(url)})` });

/** Tailwind's font sizes, rescaled inside one widget. Its classes read these variables, so every size follows. */
const TEXT_SIZES: [string, number][] = [
  ["xs", 0.75], ["sm", 0.875], ["base", 1], ["lg", 1.125], ["xl", 1.25], ["2xl", 1.5], ["3xl", 1.875], ["4xl", 2.25], ["5xl", 3], ["6xl", 3.75],
];

/**
 * Everything the widget's frame takes from an appearance: its own style, and the ink its contents use. `ink` is null when
 * the theme's colors stay, so the face knows whether to swap the theme's text classes for ones that follow the ink.
 */
export function widgetFrameStyle(appearance: WidgetAppearance): { style: CSSProperties; ink: string | null } {
  const ink = appearance.textColor ?? autoInk(appearance.background);
  const style: Record<string, string | number | undefined> = {
    ...backgroundStyle(appearance.background),
    borderRadius: appearance.radius,
    padding: appearance.padding,
    fontFamily: FONT_CSS[appearance.fontFamily],
    "--widget-font-scale": appearance.fontScale,
  };
  if (appearance.shadow !== "theme") style.boxShadow = SHADOW_CSS[appearance.shadow];
  if (appearance.borderWidth !== null) {
    style.borderWidth = appearance.borderWidth;
    style.borderStyle = "solid";
    style.borderColor = appearance.borderColor ?? "color-mix(in oklab, currentColor 18%, transparent)";
  } else if (appearance.borderColor) {
    style.borderColor = appearance.borderColor;
  }
  if (appearance.fontScale !== 1) {
    for (const [name, rem] of TEXT_SIZES) style[`--text-${name}`] = `${(rem * appearance.fontScale).toFixed(4)}rem`;
  }
  if (ink) {
    style.color = ink;
    style["--widget-ink"] = ink;
  }
  return { style: style as CSSProperties, ink };
}

export const titleStyle = (appearance: WidgetAppearance): CSSProperties => ({
  fontWeight: WEIGHT_CSS[appearance.titleWeight],
  fontStyle: appearance.titleItalic ? "italic" : undefined,
  textTransform: appearance.titleUppercase ? "uppercase" : undefined,
  letterSpacing: appearance.titleUppercase ? "0.06em" : undefined,
});
