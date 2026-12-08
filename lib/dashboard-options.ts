import {
  Bot,
  Brain,
  Briefcase,
  CalendarDays,
  ChartColumn,
  Code,
  Globe,
  Heart,
  LayoutDashboard,
  Lightbulb,
  Palette,
  Rocket,
  ShoppingBag,
  Sparkles,
  Target,
  Zap,
  type LucideIcon,
} from "lucide-react";

/** Icons a dashboard can use. The key is what gets stored in `dashboards.icon`. */
export const DASHBOARD_ICONS = {
  "layout-dashboard": LayoutDashboard,
  sparkles: Sparkles,
  rocket: Rocket,
  bot: Bot,
  brain: Brain,
  chart: ChartColumn,
  briefcase: Briefcase,
  code: Code,
  palette: Palette,
  zap: Zap,
  target: Target,
  calendar: CalendarDays,
  lightbulb: Lightbulb,
  heart: Heart,
  globe: Globe,
  "shopping-bag": ShoppingBag,
} satisfies Record<string, LucideIcon>;

export type DashboardIconKey = keyof typeof DASHBOARD_ICONS;

/**
 * Colors a dashboard can use (stored in `dashboards.color`).
 * Class names are literal strings so Tailwind can pick them up.
 */
export const DASHBOARD_COLORS = {
  blue: {
    label: "Blue",
    swatch: "bg-blue-500",
    text: "text-blue-500",
    tile: "from-blue-500 to-blue-700 shadow-blue-600/30",
    soft: "bg-blue-500/12",
    strong: "bg-blue-500/70",
  },
  violet: {
    label: "Violet",
    swatch: "bg-violet-500",
    text: "text-violet-500",
    tile: "from-violet-500 to-violet-700 shadow-violet-600/30",
    soft: "bg-violet-500/12",
    strong: "bg-violet-500/70",
  },
  emerald: {
    label: "Emerald",
    swatch: "bg-emerald-500",
    text: "text-emerald-500",
    tile: "from-emerald-500 to-emerald-700 shadow-emerald-600/30",
    soft: "bg-emerald-500/12",
    strong: "bg-emerald-500/70",
  },
  amber: {
    label: "Amber",
    swatch: "bg-amber-500",
    text: "text-amber-500",
    tile: "from-amber-400 to-amber-600 shadow-amber-500/30",
    soft: "bg-amber-500/12",
    strong: "bg-amber-500/70",
  },
  rose: {
    label: "Rose",
    swatch: "bg-rose-500",
    text: "text-rose-500",
    tile: "from-rose-500 to-rose-700 shadow-rose-600/30",
    soft: "bg-rose-500/12",
    strong: "bg-rose-500/70",
  },
  cyan: {
    label: "Cyan",
    swatch: "bg-cyan-500",
    text: "text-cyan-500",
    tile: "from-cyan-500 to-cyan-700 shadow-cyan-600/30",
    soft: "bg-cyan-500/12",
    strong: "bg-cyan-500/70",
  },
  orange: {
    label: "Orange",
    swatch: "bg-orange-500",
    text: "text-orange-500",
    tile: "from-orange-500 to-orange-700 shadow-orange-600/30",
    soft: "bg-orange-500/12",
    strong: "bg-orange-500/70",
  },
  slate: {
    label: "Slate",
    swatch: "bg-slate-600",
    text: "text-slate-500",
    tile: "from-slate-600 to-slate-800 shadow-slate-700/30",
    soft: "bg-slate-500/12",
    strong: "bg-slate-500/70",
  },
} as const;

export type DashboardColorKey = keyof typeof DASHBOARD_COLORS;

/** Starting templates (stored in `dashboards.template`). Previews are placeholders for now. */
export const DASHBOARD_TEMPLATES = [
  { key: "blank", name: "Blank", description: "Start from an empty canvas and add widgets as you go." },
  { key: "creator", name: "Creator", description: "Track content, audience growth and publishing schedule." },
  { key: "daily", name: "Daily", description: "Tasks, calendar and focus time for your day at a glance." },
  { key: "business", name: "Business", description: "Revenue, KPIs and pipeline for running the business." },
  { key: "developer", name: "Developer", description: "Deploys, agent runs, logs and repository activity." },
  { key: "marketing", name: "Marketing", description: "Campaigns, channels and conversion funnels." },
] as const;

export type DashboardTemplateKey = (typeof DASHBOARD_TEMPLATES)[number]["key"];

export const DEFAULT_ICON: DashboardIconKey = "layout-dashboard";
export const DEFAULT_COLOR: DashboardColorKey = "blue";
export const DEFAULT_TEMPLATE: DashboardTemplateKey = "blank";
/** Only for the form's `maxLength`: rca-api owns the limit (pinned by lib/api/limits.test.ts). */
export const DASHBOARD_NAME_MAX = 40;

export function isIconKey(v: string): v is DashboardIconKey {
  return Object.hasOwn(DASHBOARD_ICONS, v);
}
export function isColorKey(v: string): v is DashboardColorKey {
  return Object.hasOwn(DASHBOARD_COLORS, v);
}
export function isTemplateKey(v: string): v is DashboardTemplateKey {
  return DASHBOARD_TEMPLATES.some((t) => t.key === v);
}

export function dashboardIcon(key: string): LucideIcon {
  return isIconKey(key) ? DASHBOARD_ICONS[key] : DASHBOARD_ICONS[DEFAULT_ICON];
}
export function dashboardColor(key: string) {
  return DASHBOARD_COLORS[isColorKey(key) ? key : DEFAULT_COLOR];
}
