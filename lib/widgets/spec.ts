import type { ScheduleRule } from "@/lib/schedules/rule";
import type { WidgetAppearance } from "@/lib/widgets/appearance";
import type { WidgetBox } from "@/lib/widgets/layout";

/**
 * What a widget is made of, shared by the server and the browser. A design is data only: keys into curated themes,
 * icons and app logos, plus layouts of known blocks. A model can't put markup, styles or remote images on the page,
 * and an image URL in particular would let page text carry private data off to another site.
 */

export const WIDGET_SIZES = ["small", "medium", "large"] as const;
export type WidgetSize = (typeof WIDGET_SIZES)[number];
export const isWidgetSize = (value: unknown): value is WidgetSize => WIDGET_SIZES.includes(value as WidgetSize);
export const WIDGET_SIZE_LABELS: Record<WidgetSize, string> = { small: "Small", medium: "Medium", large: "Large" };

export const WIDGET_THEMES = [
  "ocean", "midnight", "aurora", "forest", "ember", "graphite", "dusk", "candy", "galaxy", "lagoon",
  "sunshine", "peach", "lime", "bubblegum",
  "sky", "mint", "lilac", "sand", "blush", "paper",
] as const;
export type WidgetTheme = (typeof WIDGET_THEMES)[number];

/** How a card is built, as opposed to its colors. A proposal's options each get a different one, so they're real alternatives. */
export const WIDGET_STYLES = ["clean", "classic", "illustrated", "pop", "glass", "neon", "editorial"] as const;
export type WidgetStyle = (typeof WIDGET_STYLES)[number];
/** These always carry an illustration. */
const ART_STYLES: readonly WidgetStyle[] = ["illustrated", "pop", "editorial"];
export const styleNeedsArt = (style: WidgetStyle) => ART_STYLES.includes(style);

/** Drawn in components/widgets/widget-art.tsx. */
export const WIDGET_ILLUSTRATIONS = [
  "rocket", "growth", "coins", "crypto", "weather", "globe", "mail", "code", "news", "trophy",
  "health", "shopping", "target", "calendar", "team", "shield", "plant", "megaphone", "video", "analytics",
] as const;
export type WidgetIllustration = (typeof WIDGET_ILLUSTRATIONS)[number];

export const WIDGET_PATTERNS = ["none", "dots", "rings", "waves", "glyph"] as const;
export type WidgetPattern = (typeof WIDGET_PATTERNS)[number];

export const WIDGET_ICONS = [
  "activity", "alarm", "award", "banknote", "bar-chart", "bell", "bitcoin", "book", "briefcase", "bug", "calendar", "chart-pie", "check-circle", "clock", "cloud", "code", "coins",
  "credit-card", "database", "dollar", "file-text", "flame", "git-pull-request", "globe", "heart", "inbox", "line-chart", "list-checks", "mail", "map-pin", "megaphone", "message",
  "newspaper", "package", "plane", "rocket", "search", "shield", "shopping-cart", "sparkles", "star", "sun", "target", "trending-up", "trophy", "users", "video", "wallet", "zap",
] as const;
export type WidgetIcon = (typeof WIDGET_ICONS)[number];

/**
 * What a widget draws: its whole card, not just its colors, so two widgets with different forms don't look alike. Which ones are
 * possible depends on the data (see formFits). The first 13 are drawn in widget-forms.tsx, the rest in widget-forms-rich.tsx.
 */
export const WIDGET_FORMS = [
  "number", "trend", "bars", "heat", "gauge", "waffle", "ranking", "split", "tiles", "feed", "podium", "timeline", "scene",
  "overview", "rows", "checklist", "inbox", "headlines", "activity", "agenda", "forecast", "rings", "dials", "meters", "donut", "digest",
] as const;
export type WidgetForm = (typeof WIDGET_FORMS)[number];

/**
 * How a form is built, which is what makes two designs different layouts rather than recolors. Designs offered together come
 * from different families whenever the data fits enough of them.
 */
export const FORM_FAMILY: Record<WidgetForm, string> = {
  number: "hero", scene: "hero",
  trend: "line", overview: "line",
  bars: "columns",
  heat: "grid", waffle: "grid", tiles: "grid",
  gauge: "dial", rings: "dial", dials: "dial",
  ranking: "meter", meters: "meter",
  split: "share", donut: "share",
  feed: "rows", rows: "rows", activity: "rows", inbox: "rows", checklist: "rows",
  headlines: "cards", digest: "cards", podium: "cards",
  timeline: "rail", agenda: "rail",
  forecast: "strip",
};

/** How widgets were laid out before forms. Saved designs still hold these, and they only hint at the form to draw now. */
type LegacyLayout = { main: { type: string; chartForm?: string | null; listStyle?: string | null }[]; side: { type: string; chartForm?: string | null; listStyle?: string | null }[] };

/** `form` is missing on widgets made before forms existed, and `style` and `illustration` on older ones still. See resolveWidgetForm. */
export type WidgetDesign = {
  name: string;
  form?: WidgetForm | null;
  style?: WidgetStyle | null;
  theme: WidgetTheme;
  icon: WidgetIcon;
  illustration?: WidgetIllustration | null;
  logo: string | null;
  pattern: WidgetPattern;
  layouts?: { medium?: LegacyLayout };
  medium?: LegacyLayout;
};

export type WidgetSentiment = "good" | "bad" | "neutral";
export type WidgetDirection = "up" | "down" | "flat";

/** `icon` is missing on figures saved before it existed. */
export type WidgetFigure = { label: string; value: string; delta: string | null; direction: WidgetDirection | null; sentiment: WidgetSentiment | null; icon?: WidgetIcon | null };

/** Everything after `icon` is optional, because items saved before it existed don't have it. */
export type WidgetItem = {
  title: string;
  subtitle: string | null;
  meta: string | null;
  url: string | null;
  icon: WidgetIcon | null;
  /** A number for the row, such as a price or follower count. */
  value?: string | null;
  delta?: string | null;
  direction?: WidgetDirection | null;
  sentiment?: WidgetSentiment | null;
  /** A short badge, such as Active or Idle. Its sentiment colors it. */
  status?: string | null;
  /** Set on to-do items: whether it's done. Null on anything else. */
  done?: boolean | null;
  /** A small sparkline for the row, oldest first. */
  trend?: number[] | null;
  /** A connected app's logo, by catalog slug. */
  logo?: string | null;
};

/** One target among several, such as steps, calories and minutes, each with its own goal. */
export type WidgetGoal = { label: string; value: number; max: number; display: string | null; icon: WidgetIcon | null };

export type WidgetData = {
  headline: WidgetFigure | null;
  stats: WidgetFigure[];
  series: { label: string; points: { label: string; value: number }[] } | null;
  items: WidgetItem[];
  parts: { label: string; value: number; display: string | null }[];
  progress: { label: string; value: number; max: number; caption: string | null } | null;
  /** Missing on widgets saved before goals existed. */
  goals?: WidgetGoal[];
  note: string | null;
};

const MAX_STATS = 6;
const MAX_ITEMS = 12;
const MAX_POINTS = 60;
const MAX_PARTS = 5;
const MAX_GOALS = 4;
const MAX_TREND = 24;

/** Only web links become clickable, so a model can't write a script link. */
function safeUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

const short = (value: string, max: number) => value.trim().slice(0, max);
const shortOrNull = (value: string | null | undefined, max: number) => (value?.trim() ? short(value, max) : null);

function cleanFigure(figure: WidgetFigure): WidgetFigure {
  return {
    label: short(figure.label, 40),
    value: short(figure.value, 24),
    delta: shortOrNull(figure.delta, 24),
    direction: figure.direction ?? null,
    sentiment: figure.sentiment ?? null,
    icon: figure.icon ?? null,
  };
}

function cleanItem(item: WidgetItem): WidgetItem {
  const trend = item.trend?.filter((value) => Number.isFinite(value)).slice(-MAX_TREND) ?? [];
  return {
    title: short(item.title, 140),
    subtitle: shortOrNull(item.subtitle, 200),
    meta: shortOrNull(item.meta, 24),
    url: safeUrl(item.url),
    icon: item.icon ?? null,
    value: shortOrNull(item.value, 20),
    delta: shortOrNull(item.delta, 16),
    direction: item.direction ?? null,
    sentiment: item.sentiment ?? null,
    status: shortOrNull(item.status, 16),
    done: typeof item.done === "boolean" ? item.done : null,
    trend: trend.length >= 3 ? trend : null,
    logo: item.logo ? short(item.logo, 40) : null,
  };
}

/** Goals saved before they existed read as none. */
export const widgetGoals = (data: WidgetData): WidgetGoal[] => data.goals ?? [];

/** Caps everything a model sent. Past the limit, parts fold into "Other", so the whole still adds up. */
export function cleanWidgetData(data: WidgetData, { minPoints = 2 }: { minPoints?: number } = {}): WidgetData {
  const parts = data.parts.filter((part) => Number.isFinite(part.value) && part.value > 0).map((part) => ({ label: short(part.label, 30), value: part.value, display: shortOrNull(part.display, 16) }));
  const kept = parts.length > MAX_PARTS ? parts.slice(0, MAX_PARTS - 1) : parts;
  const rest = parts.slice(kept.length).reduce((sum, part) => sum + part.value, 0);
  const points = data.series?.points.filter((point) => Number.isFinite(point.value)).slice(-MAX_POINTS).map((point) => ({ label: short(point.label, 24), value: point.value })) ?? [];
  const progress = data.progress;

  return {
    headline: data.headline?.value.trim() ? cleanFigure(data.headline) : null,
    stats: data.stats.filter((stat) => stat.value.trim()).slice(0, MAX_STATS).map(cleanFigure),
    series: data.series && points.length >= minPoints ? { label: short(data.series.label, 40), points } : null,
    items: data.items
      .filter((item) => item.title.trim())
      .slice(0, MAX_ITEMS)
      .map(cleanItem),
    parts: rest > 0 ? [...kept, { label: "Other", value: rest, display: null }] : kept,
    progress: progress && Number.isFinite(progress.value) && Number.isFinite(progress.max) && progress.max > 0 ? { label: short(progress.label, 40), value: Math.min(Math.max(progress.value, 0), progress.max), max: progress.max, caption: shortOrNull(progress.caption, 40) } : null,
    goals: widgetGoals(data)
      .filter((goal) => goal.label.trim() && Number.isFinite(goal.value) && Number.isFinite(goal.max) && goal.max > 0)
      .slice(0, MAX_GOALS)
      .map((goal) => ({ label: short(goal.label, 30), value: Math.max(goal.value, 0), max: goal.max, display: shortOrNull(goal.display, 16), icon: goal.icon ?? null })),
    note: shortOrNull(data.note, 240),
  };
}

/** A chat reply usually has only part of a widget's data, such as today's price, and that mustn't wipe its chart. */
export function mergeWidgetData(current: WidgetData, update: WidgetData): WidgetData {
  return {
    headline: update.headline ?? current.headline,
    stats: update.stats.length > 0 ? update.stats : current.stats,
    series: update.series ?? current.series,
    items: update.items.length > 0 ? update.items : current.items,
    parts: update.parts.length > 0 ? update.parts : current.parts,
    progress: update.progress ?? current.progress,
    goals: widgetGoals(update).length > 0 ? widgetGoals(update) : widgetGoals(current),
    note: update.note ?? current.note,
  };
}

/** Whether there's anything to save or draw. A note alone doesn't count, because cards don't show notes. */
export function dataHasContent(data: WidgetData): boolean {
  return !!data.headline || data.stats.length > 0 || !!data.series?.points.length || data.items.length > 0 || data.parts.length > 0 || !!data.progress || widgetGoals(data).length > 0;
}

/** The headline and then the other figures, without repeating one. */
export function widgetFigures(data: WidgetData): WidgetFigure[] {
  const figures = data.headline ? [data.headline, ...data.stats] : data.stats;
  return figures.filter((figure, index) => figures.findIndex((other) => other.label === figure.label && other.value === figure.value) === index);
}

/** A trend needs real history: with fewer points a graph says less than the number does. */
const MIN_CHART_POINTS = 3;
const MIN_HEAT_POINTS = 7;

/** Whether the data can fill a form. This is what stops a graph being drawn for numbers with no history behind them. */
export function formFits(form: WidgetForm, data: WidgetData, { illustration = false }: { illustration?: boolean } = {}): boolean {
  const points = data.series?.points.length ?? 0;
  const figures = widgetFigures(data).length;
  const items = data.items;
  const goals = widgetGoals(data).length;
  switch (form) {
    case "overview":
      return points >= MIN_CHART_POINTS && figures >= 2;
    case "rows":
      return items.filter((item) => item.value).length >= 2;
    case "checklist":
      return items.filter((item) => typeof item.done === "boolean").length >= 2;
    case "inbox":
      return figures >= 2 && items.length >= 2;
    case "headlines":
    case "digest":
      return items.length >= 2;
    case "activity":
      return items.filter((item) => item.status).length >= 2;
    case "agenda":
      return items.filter((item) => item.meta).length >= 2;
    case "forecast":
      return figures > 0 && items.filter((item) => item.value).length >= 3;
    case "rings":
    case "dials":
    case "meters":
      return goals >= 2;
    case "donut":
      return data.parts.length >= 2;
    case "number":
      return figures > 0;
    case "trend":
    case "bars":
      return points >= MIN_CHART_POINTS;
    case "heat":
      return points >= MIN_HEAT_POINTS;
    case "gauge":
    case "waffle":
      return !!data.progress;
    case "ranking":
    case "split":
      return data.parts.length >= 2;
    case "tiles":
      return figures >= 2;
    case "feed":
      return data.items.length > 0;
    case "podium":
    case "timeline":
      return data.items.length >= 2;
    case "scene":
      return illustration && figures > 0;
  }
}

export const fittingForms = (data: WidgetData, options?: { illustration?: boolean }) => WIDGET_FORMS.filter((form) => formFits(form, data, options));

/** The closest form an old layout was aiming for, in the order that says the most about the widget. */
function legacyFormHints(design: WidgetDesign, data: WidgetData): WidgetForm[] {
  const layout = design.layouts?.medium ?? design.medium;
  if (!layout) return [];
  const blocks = [...layout.main, ...layout.side];
  const has = (type: string) => blocks.find((block) => block.type === type);
  const chart = has("chart");
  const list = has("list");
  const figures = widgetFigures(data).length;
  return [
    ...(chart ? [chart.chartForm === "bars" ? ("bars" as const) : ("trend" as const)] : []),
    ...(list ? [list.listStyle === "ranked" ? ("podium" as const) : list.listStyle === "timeline" ? ("timeline" as const) : ("feed" as const)] : []),
    ...(has("progress") ? ["gauge" as const] : []),
    ...(has("parts") ? ["split" as const] : []),
    ...(design.illustration && design.style && styleNeedsArt(design.style) ? ["scene" as const] : []),
    ...(figures >= 4 ? ["tiles" as const] : []),
  ];
}

/** When a saved form can't be filled, the next most visual one that can. Together these cover everything a card can draw. */
const FALLBACK_FORMS: WidgetForm[] = ["trend", "gauge", "meters", "ranking", "tiles", "feed", "number"];

/** The form to draw, or null if there's nothing to draw yet. A chart's data can drop away and old designs have no form, so this always looks at the data. */
export function resolveWidgetForm(design: WidgetDesign, data: WidgetData): WidgetForm | null {
  const options = { illustration: !!design.illustration };
  const wanted = [...(design.form ? [design.form] : legacyFormHints(design, data)), ...FALLBACK_FORMS];
  return wanted.find((form) => formFits(form, data, options)) ?? null;
}

/** The design as it's saved once picked, with its form settled and no trace of the old layouts. */
export function chosenDesign(design: WidgetDesign, data: WidgetData): WidgetDesign {
  const { layouts: _layouts, medium: _medium, ...look } = design;
  return { ...look, form: resolveWidgetForm(design, data) };
}

/** The fields a form draws, so an update knows what to keep filled. */
export const FORM_FIELDS: Record<WidgetForm, (keyof WidgetData)[]> = {
  number: ["headline", "stats"],
  trend: ["headline", "series"],
  bars: ["headline", "series"],
  heat: ["headline", "series"],
  gauge: ["progress", "stats"],
  waffle: ["progress"],
  ranking: ["parts"],
  split: ["parts"],
  tiles: ["headline", "stats"],
  feed: ["items"],
  podium: ["items"],
  timeline: ["items"],
  scene: ["headline", "stats"],
  overview: ["headline", "stats", "series"],
  rows: ["items"],
  checklist: ["items", "progress"],
  inbox: ["headline", "stats", "items"],
  headlines: ["items"],
  activity: ["items"],
  agenda: ["headline", "items"],
  forecast: ["headline", "stats", "items"],
  rings: ["goals"],
  dials: ["goals"],
  meters: ["goals"],
  donut: ["headline", "parts"],
  digest: ["headline", "items"],
};

/** A widget as the browser gets it. */
export type WidgetRecord = {
  id: string;
  agentId: string;
  title: string;
  subtitle: string | null;
  design: WidgetDesign;
  data: WidgetData;
  size: WidgetSize;
  layout: WidgetBox | null;
  appearance: WidgetAppearance;
  locked: boolean;
  /** Null for a snapshot that never updates. */
  schedule: ScheduleRule | null;
  scheduleEnabled: boolean;
  timezone: string;
  dataUpdatedAt: string;
  syncError: string | null;
  refreshing: boolean;
  /** When it next updates, from rca-api; missing on records built from a database row (the select and schedule routes). */
  nextRunAt?: string | null;
};

export type WidgetEditField = "title" | "subtitle" | "data" | "design" | "schedule";

/** The most designs a card offers at once. */
export const MAX_PROPOSED_DESIGNS = 4;

/** Designs waiting on the user, shown on a chat card. With `edit`, picking one changes an existing widget instead of adding a new one. */
export type WidgetProposal = {
  id: string;
  title: string;
  subtitle: string | null;
  data: WidgetData;
  designs: WidgetDesign[];
  schedule: ScheduleRule | null;
  /** Only on cards saved before schedules were rules. */
  cadence?: string | null;
  edit?: { widgetId: string; changes: string[] };
};

/** How a proposal ended. Without one, the user can still pick. */
export type WidgetProposalOutcome = { status: "added"; chosen: number } | { status: "gone" };
