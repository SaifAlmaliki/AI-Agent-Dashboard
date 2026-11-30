import {
  Activity, AlarmClock, Award, Banknote, BarChart3, Bell, Bitcoin, BookOpen, Briefcase, Bug, Calendar, ChartPie, CheckCircle2, Clock, Cloud, Code2, Coins, CreditCard, Database,
  DollarSign, FileText, Flame, GitPullRequest, Globe, Heart, Inbox, LineChart, ListChecks, Mail, MapPin, Megaphone, MessageSquare, Newspaper, Package, Plane, Rocket, Search,
  Shield, ShoppingCart, Sparkles, Star, Sun, Target, TrendingUp, Trophy, Users, Video, Wallet, Zap, type LucideIcon,
} from "lucide-react";
import type { WidgetIcon, WidgetSentiment, WidgetStyle, WidgetTheme } from "@/lib/widgets/spec";

export const WIDGET_ICON_COMPONENTS: Record<WidgetIcon, LucideIcon> = {
  activity: Activity, alarm: AlarmClock, award: Award, banknote: Banknote, "bar-chart": BarChart3, bell: Bell, bitcoin: Bitcoin, book: BookOpen, briefcase: Briefcase, bug: Bug,
  calendar: Calendar, "chart-pie": ChartPie, "check-circle": CheckCircle2, clock: Clock, cloud: Cloud, code: Code2, coins: Coins, "credit-card": CreditCard, database: Database,
  dollar: DollarSign, "file-text": FileText, flame: Flame, "git-pull-request": GitPullRequest, globe: Globe, heart: Heart, inbox: Inbox, "line-chart": LineChart, "list-checks": ListChecks,
  mail: Mail, "map-pin": MapPin, megaphone: Megaphone, message: MessageSquare, newspaper: Newspaper, package: Package, plane: Plane, rocket: Rocket, search: Search, shield: Shield,
  "shopping-cart": ShoppingCart, sparkles: Sparkles, star: Star, sun: Sun, target: Target, "trending-up": TrendingUp, trophy: Trophy, users: Users, video: Video, wallet: Wallet, zap: Zap,
};

export type WidgetThemeClasses = {
  /** The card's background and main text. */
  root: string;
  muted: string;
  /** The icon's tile. */
  tile: string;
  /** Charts draw in currentColor, so this sets the marks' color. */
  mark: string;
  /** A meter's unfilled part. */
  track: string;
  /** The meter's fill. */
  fill: string;
  hover: string;
  divider: string;
  /** SVG text fill for axis labels. */
  axis: string;
  /** Shares of a whole, in order. */
  parts: string[];
  /** The same colors as `parts`, as text colors, for SVG marks drawn in currentColor. */
  partInk: string[];
  /** Text that reads on `fill`, such as a check mark in a ticked box. */
  onFill: string;
  /** One ink for all text, with the arrow alone showing whether a change went up or down. */
  rich: boolean;
  /** Extra classes on a headline number. */
  hero?: string;
};

/**
 * Shares of a whole, in a fixed order so a part keeps its color as the data changes. These are the validated categorical
 * steps for light and dark surfaces. On a gradient hues would clash, so shares step down in one ink instead, and the
 * legend beside them prints each value, so color is never the only way to read them.
 */
const SOFT_PARTS = ["bg-[#2a78d6] dark:bg-[#3987e5]", "bg-[#eb6834] dark:bg-[#d95926]", "bg-[#1baf7a] dark:bg-[#199e70]", "bg-[#eda100] dark:bg-[#c98500]", "bg-[#e87ba4] dark:bg-[#d55181]"];
const DARK_PARTS = ["bg-[#3987e5]", "bg-[#d95926]", "bg-[#199e70]", "bg-[#c98500]", "bg-[#d55181]"];
const WHITE_PARTS = ["bg-white", "bg-white/75", "bg-white/55", "bg-white/40", "bg-white/25"];
const INK_PARTS = ["bg-slate-950", "bg-slate-950/75", "bg-slate-950/55", "bg-slate-950/40", "bg-slate-950/25"];
const SOFT_PART_INK = ["text-[#2a78d6] dark:text-[#3987e5]", "text-[#eb6834] dark:text-[#d95926]", "text-[#1baf7a] dark:text-[#199e70]", "text-[#eda100] dark:text-[#c98500]", "text-[#e87ba4] dark:text-[#d55181]"];
const DARK_PART_INK = ["text-[#3987e5]", "text-[#d95926]", "text-[#199e70]", "text-[#c98500]", "text-[#d55181]"];
const WHITE_PART_INK = ["text-white", "text-white/75", "text-white/55", "text-white/40", "text-white/25"];
const SLATE_PART_INK = ["text-slate-950", "text-slate-950/75", "text-slate-950/55", "text-slate-950/40", "text-slate-950/25"];

/** Rich themes keep white text at 4.5:1 or better on every gradient stop. Literal classes, so Tailwind can see them. */
const rich = (root: string): WidgetThemeClasses => ({
  root: `bg-gradient-to-br ${root} text-white shadow-md`,
  muted: "text-white/90",
  tile: "bg-white/15 text-white",
  mark: "text-white",
  track: "bg-white/20",
  fill: "bg-white",
  hover: "hover:bg-white/10",
  divider: "divide-white/15",
  axis: "fill-white/90",
  parts: WHITE_PARTS,
  partInk: WHITE_PART_INK,
  onFill: "text-slate-900",
  rich: true,
});

/** Dark ink on bright colors, the same in light and dark mode. Every stop keeps 7:1 or better. */
const inked = (root: string): Omit<WidgetThemeClasses, "root"> & { root: string } => ({
  root,
  muted: "text-slate-800",
  tile: "bg-slate-950/10 text-slate-950",
  mark: "text-slate-950",
  track: "bg-slate-950/15",
  fill: "bg-slate-950",
  hover: "hover:bg-slate-950/10",
  divider: "divide-slate-950/15",
  axis: "fill-slate-800",
  parts: INK_PARTS,
  partInk: SLATE_PART_INK,
  onFill: "text-white",
  rich: true,
});
const bright = (root: string) => inked(`bg-gradient-to-br ${root} text-slate-950 shadow-md`);

const soft = (root: string, tile: string, mark: string, track: string, fill: string): WidgetThemeClasses => ({
  root: `border bg-gradient-to-br ${root} text-slate-900 shadow-xs dark:text-slate-50`,
  muted: "text-slate-600 dark:text-slate-300",
  tile,
  mark,
  track,
  fill,
  hover: "hover:bg-slate-900/5 dark:hover:bg-white/10",
  divider: "divide-slate-900/10 dark:divide-white/10",
  axis: "fill-slate-600 dark:fill-slate-300",
  parts: SOFT_PARTS,
  partInk: SOFT_PART_INK,
  onFill: "text-white dark:text-slate-950",
  rich: false,
});

export const WIDGET_THEME_CLASSES: Record<WidgetTheme, WidgetThemeClasses> = {
  ocean: rich("from-blue-900 via-blue-800 to-cyan-800"),
  midnight: rich("from-slate-950 via-slate-900 to-indigo-900"),
  aurora: rich("from-violet-900 via-purple-800 to-fuchsia-800"),
  forest: rich("from-emerald-950 via-emerald-900 to-teal-800"),
  ember: rich("from-rose-900 via-red-800 to-orange-800"),
  graphite: rich("from-neutral-900 via-neutral-800 to-neutral-700"),
  dusk: rich("from-indigo-900 via-fuchsia-900 to-rose-800"),
  candy: rich("from-pink-700 via-rose-700 to-orange-800"),
  galaxy: rich("from-blue-700 via-violet-700 to-fuchsia-700"),
  lagoon: rich("from-teal-800 via-cyan-800 to-blue-700"),
  sunshine: bright("from-yellow-300 via-amber-300 to-orange-300"),
  peach: bright("from-orange-200 via-pink-200 to-rose-300"),
  lime: bright("from-lime-300 via-emerald-300 to-teal-300"),
  bubblegum: bright("from-pink-300 via-fuchsia-300 to-violet-300"),
  sky: soft("from-sky-50 to-blue-100 dark:from-sky-950 dark:to-blue-950", "bg-blue-600 text-white", "text-blue-600 dark:text-blue-400", "bg-blue-600/15 dark:bg-blue-400/20", "bg-blue-600 dark:bg-blue-400"),
  mint: soft("from-emerald-50 to-teal-100 dark:from-emerald-950 dark:to-teal-950", "bg-emerald-700 text-white", "text-emerald-700 dark:text-emerald-400", "bg-emerald-700/15 dark:bg-emerald-400/20", "bg-emerald-700 dark:bg-emerald-400"),
  lilac: soft("from-violet-50 to-fuchsia-100 dark:from-violet-950 dark:to-fuchsia-950", "bg-violet-600 text-white", "text-violet-600 dark:text-violet-400", "bg-violet-600/15 dark:bg-violet-400/20", "bg-violet-600 dark:bg-violet-400"),
  sand: soft("from-amber-50 to-orange-100 dark:from-amber-950 dark:to-orange-950", "bg-orange-700 text-white", "text-orange-700 dark:text-orange-400", "bg-orange-700/15 dark:bg-orange-400/20", "bg-orange-700 dark:bg-orange-400"),
  blush: soft("from-rose-50 to-pink-100 dark:from-rose-950 dark:to-pink-950", "bg-rose-600 text-white", "text-rose-600 dark:text-rose-400", "bg-rose-600/15 dark:bg-rose-400/20", "bg-rose-600 dark:bg-rose-400"),
  paper: soft("from-card to-card", "bg-primary text-primary-foreground", "text-primary", "bg-primary/15", "bg-primary"),
};

type Family = "blue" | "violet" | "pink" | "orange" | "amber" | "green" | "teal" | "slate";

/** A style has its own treatment of color, so each theme picks a color family for it. */
const THEME_FAMILY: Record<WidgetTheme, Family> = {
  ocean: "blue", midnight: "slate", aurora: "violet", forest: "green", ember: "orange", graphite: "slate", dusk: "pink", candy: "pink", galaxy: "violet", lagoon: "teal",
  sunshine: "amber", peach: "orange", lime: "green", bubblegum: "pink", sky: "blue", mint: "green", lilac: "violet", sand: "amber", blush: "pink", paper: "blue",
};

/** Flat color, thick ink outline and a hard shadow. */
const POP_FILL: Record<Family, string> = { blue: "bg-sky-300", violet: "bg-violet-300", pink: "bg-pink-300", orange: "bg-orange-300", amber: "bg-amber-300", green: "bg-green-300", teal: "bg-teal-300", slate: "bg-slate-200" };

/** Literal classes, so Tailwind can see them. */
const NEON: Record<Family, { root: string; tile: string; mark: string; track: string; fill: string; glow: string; glowAlt: string }> = {
  blue: { root: "border-sky-400/50 shadow-sky-500/40", tile: "bg-sky-400/15 text-sky-300", mark: "text-sky-300", track: "bg-sky-400/20", fill: "bg-sky-400", glow: "bg-sky-500/40", glowAlt: "bg-indigo-500/40" },
  violet: { root: "border-violet-400/50 shadow-violet-500/40", tile: "bg-violet-400/15 text-violet-300", mark: "text-violet-300", track: "bg-violet-400/20", fill: "bg-violet-400", glow: "bg-violet-500/40", glowAlt: "bg-fuchsia-500/40" },
  pink: { root: "border-pink-400/50 shadow-pink-500/40", tile: "bg-pink-400/15 text-pink-300", mark: "text-pink-300", track: "bg-pink-400/20", fill: "bg-pink-400", glow: "bg-pink-500/40", glowAlt: "bg-purple-500/40" },
  orange: { root: "border-orange-400/50 shadow-orange-500/40", tile: "bg-orange-400/15 text-orange-300", mark: "text-orange-300", track: "bg-orange-400/20", fill: "bg-orange-400", glow: "bg-orange-500/40", glowAlt: "bg-rose-500/40" },
  amber: { root: "border-amber-400/50 shadow-amber-500/40", tile: "bg-amber-400/15 text-amber-300", mark: "text-amber-300", track: "bg-amber-400/20", fill: "bg-amber-400", glow: "bg-amber-500/35", glowAlt: "bg-orange-500/40" },
  green: { root: "border-emerald-400/50 shadow-emerald-500/40", tile: "bg-emerald-400/15 text-emerald-300", mark: "text-emerald-300", track: "bg-emerald-400/20", fill: "bg-emerald-400", glow: "bg-emerald-500/40", glowAlt: "bg-lime-500/30" },
  teal: { root: "border-teal-400/50 shadow-teal-500/40", tile: "bg-teal-400/15 text-teal-300", mark: "text-teal-300", track: "bg-teal-400/20", fill: "bg-teal-400", glow: "bg-teal-500/40", glowAlt: "bg-cyan-500/40" },
  slate: { root: "border-cyan-300/50 shadow-cyan-400/30", tile: "bg-cyan-300/15 text-cyan-200", mark: "text-cyan-200", track: "bg-cyan-300/20", fill: "bg-cyan-300", glow: "bg-cyan-500/30", glowAlt: "bg-blue-500/40" },
};

const GLASS_BLOBS: Record<Family, [string, string, string]> = {
  blue: ["bg-blue-500", "bg-cyan-400", "bg-violet-500"],
  violet: ["bg-violet-500", "bg-fuchsia-500", "bg-sky-500"],
  pink: ["bg-pink-500", "bg-orange-400", "bg-purple-500"],
  orange: ["bg-orange-500", "bg-pink-500", "bg-amber-400"],
  amber: ["bg-amber-400", "bg-rose-500", "bg-orange-500"],
  green: ["bg-emerald-500", "bg-lime-400", "bg-cyan-500"],
  teal: ["bg-teal-400", "bg-blue-500", "bg-emerald-400"],
  slate: ["bg-slate-400", "bg-indigo-500", "bg-sky-500"],
};

const EDITORIAL: Record<Family, { band: string; tile: string; mark: string; track: string; fill: string }> = {
  blue: { band: "bg-blue-600", tile: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200", mark: "text-blue-600 dark:text-blue-400", track: "bg-blue-600/15 dark:bg-blue-400/20", fill: "bg-blue-600 dark:bg-blue-400" },
  violet: { band: "bg-violet-600", tile: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-200", mark: "text-violet-600 dark:text-violet-400", track: "bg-violet-600/15 dark:bg-violet-400/20", fill: "bg-violet-600 dark:bg-violet-400" },
  pink: { band: "bg-pink-600", tile: "bg-pink-100 text-pink-800 dark:bg-pink-950 dark:text-pink-200", mark: "text-pink-600 dark:text-pink-400", track: "bg-pink-600/15 dark:bg-pink-400/20", fill: "bg-pink-600 dark:bg-pink-400" },
  orange: { band: "bg-orange-600", tile: "bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-200", mark: "text-orange-600 dark:text-orange-400", track: "bg-orange-600/15 dark:bg-orange-400/20", fill: "bg-orange-600 dark:bg-orange-400" },
  amber: { band: "bg-amber-500", tile: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200", mark: "text-amber-600 dark:text-amber-400", track: "bg-amber-600/15 dark:bg-amber-400/20", fill: "bg-amber-600 dark:bg-amber-400" },
  green: { band: "bg-emerald-600", tile: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200", mark: "text-emerald-600 dark:text-emerald-400", track: "bg-emerald-600/15 dark:bg-emerald-400/20", fill: "bg-emerald-600 dark:bg-emerald-400" },
  teal: { band: "bg-teal-600", tile: "bg-teal-100 text-teal-800 dark:bg-teal-950 dark:text-teal-200", mark: "text-teal-600 dark:text-teal-400", track: "bg-teal-600/15 dark:bg-teal-400/20", fill: "bg-teal-600 dark:bg-teal-400" },
  slate: { band: "bg-slate-700", tile: "bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-200", mark: "text-slate-700 dark:text-slate-300", track: "bg-slate-700/15 dark:bg-slate-300/20", fill: "bg-slate-700 dark:bg-slate-300" },
};

/** A solid, saturated icon tile, the way the clean cards in the gallery lead with color. */
const CLEAN_TILE: Record<Family, string> = {
  blue: "bg-gradient-to-br from-sky-500 to-blue-600 text-white",
  violet: "bg-gradient-to-br from-violet-500 to-indigo-600 text-white",
  pink: "bg-gradient-to-br from-pink-500 to-rose-600 text-white",
  orange: "bg-gradient-to-br from-orange-400 to-red-500 text-white",
  amber: "bg-gradient-to-br from-amber-400 to-orange-500 text-white",
  green: "bg-gradient-to-br from-emerald-500 to-teal-600 text-white",
  teal: "bg-gradient-to-br from-teal-400 to-cyan-600 text-white",
  slate: "bg-gradient-to-br from-slate-600 to-slate-800 text-white",
};

/**
 * Tinted chips for things that sit side by side, such as inbox categories or calendar events, each in its own hue.
 * On a colored card hues would clash, so they all take a light wash of the card's own ink.
 */
const CHIPS = [
  { bg: "bg-violet-500/10 dark:bg-violet-400/15", ink: "text-violet-600 dark:text-violet-300", bar: "bg-violet-500" },
  { bg: "bg-sky-500/10 dark:bg-sky-400/15", ink: "text-sky-600 dark:text-sky-300", bar: "bg-sky-500" },
  { bg: "bg-orange-500/10 dark:bg-orange-400/15", ink: "text-orange-600 dark:text-orange-300", bar: "bg-orange-500" },
  { bg: "bg-emerald-500/10 dark:bg-emerald-400/15", ink: "text-emerald-600 dark:text-emerald-300", bar: "bg-emerald-500" },
  { bg: "bg-rose-500/10 dark:bg-rose-400/15", ink: "text-rose-600 dark:text-rose-300", bar: "bg-rose-500" },
];
const WASH_CHIP = { bg: "bg-current/10", ink: "", bar: "bg-current" };

export function chipClasses(theme: WidgetThemeClasses, index: number) {
  return theme.rich ? WASH_CHIP : CHIPS[index % CHIPS.length];
}

/** A change as a small pill, green for good news and red for bad. On a colored card it's a wash of the card's ink, and the arrow says which way. */
export function deltaPillClass(sentiment: WidgetSentiment | null, theme: WidgetThemeClasses): string {
  if (theme.rich) return "bg-current/12";
  if (sentiment === "good") return "bg-emerald-500/12 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300";
  if (sentiment === "bad") return "bg-red-500/12 text-red-700 dark:bg-red-400/15 dark:text-red-300";
  return "bg-slate-500/10 text-slate-700 dark:bg-white/10 dark:text-slate-200";
}

/** The classes a card uses for a style and theme. A design from before styles existed has none, and draws as classic. */
export function widgetSkin(style: WidgetStyle | null | undefined, theme: WidgetTheme): WidgetThemeClasses {
  const family = THEME_FAMILY[theme];
  switch (style) {
    case "pop":
      return { ...inked(`border-2 border-slate-950 ${POP_FILL[family]} text-slate-950 shadow-[4px_4px_0_0_#020617] dark:shadow-[4px_4px_0_0_#f8fafc]`), tile: "border-2 border-slate-950 bg-white text-slate-950", hero: "font-black" };
    case "glass":
      // White text stays at 5:1 or better over any blob, through the dark pane the card draws behind it.
      return { ...WIDGET_THEME_CLASSES.graphite, root: "border border-white/15 bg-indigo-950 text-white shadow-md", tile: "bg-white/20 text-white", track: "bg-white/25" };
    case "neon": {
      const neon = NEON[family];
      return {
        root: `border ${neon.root} bg-slate-950 text-slate-50 shadow-[0_0_24px_-4px]`,
        muted: "text-slate-300",
        tile: neon.tile,
        mark: neon.mark,
        track: neon.track,
        fill: neon.fill,
        hover: "hover:bg-white/10",
        divider: "divide-white/15",
        axis: "fill-slate-300",
        parts: DARK_PARTS,
        partInk: DARK_PART_INK,
        onFill: "text-slate-950",
        rich: true,
      };
    }
    case "editorial": {
      const editorial = EDITORIAL[family];
      return {
        root: "border bg-card text-card-foreground shadow-xs",
        muted: "text-muted-foreground",
        tile: editorial.tile,
        mark: editorial.mark,
        track: editorial.track,
        fill: editorial.fill,
        hover: "hover:bg-muted",
        divider: "divide-border",
        axis: "fill-muted-foreground",
        parts: SOFT_PARTS,
        partInk: SOFT_PART_INK,
        onFill: "text-white dark:text-slate-950",
        rich: false,
        hero: "font-serif font-bold",
      };
    }
    case "clean": {
      const clean = EDITORIAL[family];
      return {
        root: "border border-slate-900/5 bg-card text-card-foreground shadow-[0_1px_2px_rgb(15_23_42/0.04),0_8px_24px_-12px_rgb(15_23_42/0.18)] dark:border-white/10",
        muted: "text-muted-foreground",
        tile: CLEAN_TILE[family],
        mark: clean.mark,
        track: clean.track,
        fill: clean.fill,
        hover: "hover:bg-muted",
        divider: "divide-border",
        axis: "fill-muted-foreground",
        parts: SOFT_PARTS,
        partInk: SOFT_PART_INK,
        onFill: "text-white dark:text-slate-950",
        rich: false,
        hero: "font-bold",
      };
    }
    default:
      return WIDGET_THEME_CLASSES[theme];
  }
}

/** The decoration a style draws behind its content, each kept fixed so nothing external loads. */
export function styleDecorClasses(theme: WidgetTheme) {
  const family = THEME_FAMILY[theme];
  return { blobs: GLASS_BLOBS[family], glow: NEON[family].glow, glowAlt: NEON[family].glowAlt, band: EDITORIAL[family].band };
}

/** Whether a change is good news. Rich themes keep white text, and the arrow carries the direction there. */
export function deltaClass(sentiment: WidgetSentiment | null, theme: WidgetThemeClasses): string {
  if (theme.rich || !sentiment || sentiment === "neutral") return theme.muted;
  return sentiment === "good" ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400";
}
