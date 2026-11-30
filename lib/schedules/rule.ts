import { z } from "zod";
import type { ActionTaken } from "@/lib/agent-runtime/protocol";
import type { SchedulePermissions } from "@/lib/schedules/permissions";
import { isValidTimeZone } from "@/lib/widgets/format";

/**
 * When something runs, shared by the server and the browser. Regular schedules and widget updates both use this.
 * A rule is stored as data and turned into cron only when it goes to CloudHike Jobs.
 */

export const INTERVAL_MINUTES = [15, 30, 60, 120, 360, 720] as const;
export const INTERVAL_LABELS: Record<(typeof INTERVAL_MINUTES)[number], string> = { 15: "15 minutes", 30: "30 minutes", 60: "hour", 120: "2 hours", 360: "6 hours", 720: "12 hours" };
const MAX_TIMES_PER_DAY = 4;
/** Every month has these days, so a monthly run never silently skips one. */
export const MAX_DAY_OF_MONTH = 28;
const MAX_DAYS_AHEAD = 365;

const clock = z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/);
const calendarDate = z.string().regex(/^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/);

export const scheduleRuleSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("once"), date: calendarDate, time: clock }),
  z.object({ kind: z.literal("interval"), minutes: z.union(INTERVAL_MINUTES.map((minutes) => z.literal(minutes)) as [z.ZodLiteral<15>, z.ZodLiteral<30>]) }),
  z.object({ kind: z.literal("daily"), times: z.array(clock).min(1).max(MAX_TIMES_PER_DAY) }),
  z.object({ kind: z.literal("weekly"), days: z.array(z.number().int().min(0).max(6)).min(1).max(7), time: clock }),
  z.object({ kind: z.literal("monthly"), day: z.number().int().min(1).max(MAX_DAY_OF_MONTH), time: clock }),
]);

export type ScheduleRule =
  | { kind: "once"; date: string; time: string }
  | { kind: "interval"; minutes: (typeof INTERVAL_MINUTES)[number] }
  | { kind: "daily"; times: string[] }
  | { kind: "weekly"; days: number[]; time: string }
  | { kind: "monthly"; day: number; time: string };

export const WEEKDAY_LABELS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** Puts a rule's lists in order and removes repeats, so equal rules compare equal. */
export function normalizeRule(rule: ScheduleRule): ScheduleRule {
  if (rule.kind === "daily") return { ...rule, times: [...new Set(rule.times)].sort() };
  if (rule.kind === "weekly") return { ...rule, days: [...new Set(rule.days)].sort((a, b) => a - b) };
  return rule;
}

/** A number from an id, so runs spread out instead of every schedule starting on the same minute. */
function spread(seed: string, range: number): number {
  let hash = 0;
  for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) % 3600;
  return hash % range;
}

/**
 * Twice a day, around 8 AM and 6 PM. The minutes differ per widget because an agent has one browser and a
 * Free plan runs five jobs at once, so widgets that all started at 8:00 would get in each other's way.
 */
export function defaultWidgetRule(seed: string): ScheduleRule {
  const minute = String(spread(seed, 15)).padStart(2, "0");
  return { kind: "daily", times: [`08:${minute}`, `18:${minute}`] };
}

const splitClock = (value: string) => value.split(":").map(Number) as [number, number];

/**
 * The rule as cron. Cron can't say "8:00 and 18:30" in one line, so that takes two schedules: times that share a
 * minute share a line. One-time runs use a cron with a date, because Jobs' own `runAt` only reaches 7 days ahead.
 * That cron would come round again next year, so the run deletes its schedule, and the route refuses a finished one.
 */
export function cronsFor(rule: ScheduleRule, seed: string): string[] {
  switch (rule.kind) {
    case "once": {
      const [, month, day] = rule.date.split("-").map(Number);
      const [hour, minute] = splitClock(rule.time);
      return [`${minute} ${hour} ${day} ${month} *`];
    }
    case "interval": {
      if (rule.minutes < 60) {
        const offset = spread(seed, rule.minutes);
        const minutes = Array.from({ length: 60 / rule.minutes }, (_, index) => offset + index * rule.minutes);
        return [`${minutes.join(",")} * * * *`];
      }
      const minute = spread(seed, 60);
      return [rule.minutes === 60 ? `${minute} * * * *` : `${minute} */${rule.minutes / 60} * * *`];
    }
    case "daily": {
      const hoursByMinute = new Map<number, number[]>();
      for (const time of rule.times) {
        const [hour, minute] = splitClock(time);
        hoursByMinute.set(minute, [...(hoursByMinute.get(minute) ?? []), hour]);
      }
      return [...hoursByMinute].map(([minute, hours]) => `${minute} ${hours.sort((a, b) => a - b).join(",")} * * *`);
    }
    case "weekly": {
      const [hour, minute] = splitClock(rule.time);
      return [`${minute} ${hour} * * ${rule.days.join(",")}`];
    }
    case "monthly": {
      const [hour, minute] = splitClock(rule.time);
      return [`${minute} ${hour} ${rule.day} * *`];
    }
  }
}

const formatters = new Map<string, Intl.DateTimeFormat>();
function zoneFormatter(timezone: string) {
  let formatter = formatters.get(timezone);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat("en-US", { timeZone: timezone, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric" });
    formatters.set(timezone, formatter);
  }
  return formatter;
}

/** What a wall clock in this timezone shows at this moment. */
function wallClock(date: Date, timezone: string) {
  const parts = Object.fromEntries(zoneFormatter(timezone).formatToParts(date).map(({ type, value }) => [type, Number(value)]));
  return { year: parts.year, month: parts.month, day: parts.day, hour: parts.hour, minute: parts.minute, second: parts.second };
}

/** The moment a wall clock in this timezone shows this time. Two passes, because the first guess can land across a daylight saving change. */
function fromWallClock(year: number, month: number, day: number, hour: number, minute: number, timezone: string): Date {
  const target = Date.UTC(year, month - 1, day, hour, minute);
  let guess = target;
  for (let pass = 0; pass < 2; pass++) {
    const shown = wallClock(new Date(guess), timezone);
    guess += target - Date.UTC(shown.year, shown.month - 1, shown.day, shown.hour, shown.minute, shown.second);
  }
  return new Date(guess);
}

function expand(field: string, max: number): number[] | null {
  if (field === "*") return null;
  if (field.startsWith("*/")) {
    const step = Number(field.slice(2));
    return Array.from({ length: Math.ceil(max / step) }, (_, index) => index * step);
  }
  return field.split(",").map(Number);
}

/** The first time a cron line comes due after `from`. Only handles the lines cronsFor writes. */
function nextForCron(cron: string, timezone: string, from: Date): Date | null {
  const [minuteField, hourField, dayField, monthField, weekdayField] = cron.split(" ");
  const minutes = expand(minuteField, 60) ?? [];
  const hours = expand(hourField, 24) ?? Array.from({ length: 24 }, (_, index) => index);
  const days = expand(dayField, 32);
  const months = expand(monthField, 13);
  const weekdays = expand(weekdayField, 7);
  const start = wallClock(from, timezone);

  for (let offset = 0; offset <= 366; offset++) {
    const day = new Date(Date.UTC(start.year, start.month - 1, start.day + offset));
    if (days && !days.includes(day.getUTCDate())) continue;
    if (months && !months.includes(day.getUTCMonth() + 1)) continue;
    if (weekdays && !weekdays.includes(day.getUTCDay())) continue;
    for (const hour of hours) {
      for (const minute of minutes) {
        const moment = fromWallClock(day.getUTCFullYear(), day.getUTCMonth() + 1, day.getUTCDate(), hour, minute, timezone);
        if (moment > from) return moment;
      }
    }
  }
  return null;
}

/** When this rule next comes due after `from`, or null if it never will again. */
export function nextRunAfter(rule: ScheduleRule, timezone: string, seed: string, from: Date = new Date()): Date | null {
  if (rule.kind === "once") {
    const [year, month, day] = rule.date.split("-").map(Number);
    const [hour, minute] = splitClock(rule.time);
    const moment = fromWallClock(year, month, day, hour, minute, timezone);
    return moment > from ? moment : null;
  }
  const upcoming = cronsFor(rule, seed).flatMap((cron) => nextForCron(cron, timezone, from) ?? []);
  return upcoming.length > 0 ? new Date(Math.min(...upcoming.map((moment) => moment.getTime()))) : null;
}

/** What's wrong with a rule, in words for the user. A rule the schema accepted can still be in the past. */
export function ruleProblem(rule: ScheduleRule, timezone: string, seed: string, now: Date = new Date()): string | undefined {
  if (!isValidTimeZone(timezone)) return "That timezone isn't recognized.";
  if (rule.kind !== "once") return undefined;
  const [year, month, day] = rule.date.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  if (date.getUTCMonth() !== month - 1) return "That date doesn't exist.";
  const next = nextRunAfter(rule, timezone, seed, now);
  if (!next) return "That time has already passed. Pick a time in the future.";
  if (next.getTime() - now.getTime() > MAX_DAYS_AHEAD * 86_400_000) return "Pick a date within the next year.";
  return undefined;
}

export function formatClock(time: string): string {
  const [hour, minute] = splitClock(time);
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

const list = (items: string[]) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);

/** The frequency alone, for tight spaces such as a widget's footer. */
export function ruleFrequency(rule: ScheduleRule): string {
  switch (rule.kind) {
    case "once":
      return "One time";
    case "interval":
      return rule.minutes === 60 ? "Hourly" : `Every ${INTERVAL_LABELS[rule.minutes]}`;
    case "daily":
      return rule.times.length === 1 ? "Daily" : rule.times.length === 2 ? "Twice a day" : `${rule.times.length} times a day`;
    case "weekly":
      return "Weekly";
    case "monthly":
      return "Monthly";
  }
}

/** The whole rule in a sentence, such as: Twice a day at 8:07 AM and 6:07 PM. */
export function describeRule(rule: ScheduleRule): string {
  switch (rule.kind) {
    case "once": {
      const [year, month, day] = rule.date.split("-").map(Number);
      const date = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(year, month - 1, day)));
      return `Once on ${date} at ${formatClock(rule.time)}`;
    }
    case "interval":
      return `Every ${INTERVAL_LABELS[rule.minutes]}`;
    case "daily":
      return `${rule.times.length === 1 ? "Every day" : ruleFrequency(rule)} at ${list(rule.times.map(formatClock))}`;
    case "weekly":
      return `Every ${list(rule.days.map((day) => WEEKDAY_LABELS[day]))} at ${formatClock(rule.time)}`;
    case "monthly":
      return `Every month on day ${rule.day} at ${formatClock(rule.time)}`;
  }
}

/** A moment as the schedule's own timezone reads it, such as: Mon, Nov 10, 8:07 AM. */
export function formatRunTime(iso: string | Date, timezone: string): string {
  return new Intl.DateTimeFormat("en-US", { timeZone: timezone, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(iso));
}

/** What the chat's schedule card holds. `target` says whether confirming starts a new task or changes a widget's updates. */
export type ScheduleProposal = {
  id: string;
  target: "task" | "widget";
  title: string;
  /** What each run does. Null for a widget, whose brief isn't edited here. */
  brief: string | null;
  rule: ScheduleRule;
  timezone: string;
  useBrowser: boolean;
  /** A widget to refresh after each run of a task. */
  widgetId: string | null;
  /** What a run may send or change without asking. Missing on cards saved before this existed. */
  permissions?: SchedulePermissions;
  /** True if this replaces a schedule that already exists. */
  replaces: boolean;
};

export type ScheduleProposalOutcome = { status: "confirmed" } | { status: "declined" } | { status: "gone" };

export type ScheduleRunView = {
  id: string;
  title: string;
  kind: "widget" | "task";
  status: string;
  result: string | null;
  error: string | null;
  createdAt: string;
  duration: string | null;
  usedBrowser: boolean;
  actionsTaken: ActionTaken[];
};

type LastRun = { status: string; at: string } | null;

export type WidgetScheduleView = { id: string; title: string; rule: ScheduleRule; timezone: string; enabled: boolean; nextRunAt: string | null; lastRun: LastRun; running: boolean };

export type TaskScheduleView = WidgetScheduleView & { brief: string; useBrowser: boolean; permissions: SchedulePermissions; widgetId: string | null; widgetTitle: string | null; finished: boolean };

export type SchedulingView = {
  widgets: WidgetScheduleView[];
  tasks: TaskScheduleView[];
  runs: ScheduleRunView[];
  hasMoreRuns: boolean;
  /** False when the app has no public address, so Jobs can't call it and schedules only run while someone has it open. */
  jobsAvailable: boolean;
};
