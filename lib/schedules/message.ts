import { actionLabel, appForAction } from "../apps/catalog.ts";
import { hasPermissions, type SchedulePermissions } from "./permissions.ts";
import { describeRule, formatRunTime, type ScheduleRule } from "./rule.ts";

/** The actions in words, for messages to the user and the run's own record. */
export function describePermissions({ actions, browser }: SchedulePermissions): string {
  const apps = actions.map(({ action, fixed }) => {
    const where = fixed.map(({ name, value }) => `${name.replace(/_/g, " ")}: ${value}`).join(", ");
    return `${appForAction(action)?.name ?? "App"}: ${actionLabel(action)}${where ? ` (${where})` : ""}`;
  });
  return [...apps, ...(browser ? [`In the browser: ${browser}`] : [])].join("; ");
}

/** What the chat says once the user confirmed a schedule. `nextRunAt` is the first run time rca-api worked out. */
export function confirmMessage(schedule: { title: string; rule: ScheduleRule; timezone: string; permissions: SchedulePermissions }, nextRunAt: string | null): string {
  const first = nextRunAt ? ` The first run is ${formatRunTime(nextRunAt, schedule.timezone)}.` : "";
  const allowed = hasPermissions(schedule.permissions) ? ` Each run will do this without asking: ${describePermissions(schedule.permissions)}.` : "";
  return `Scheduled "${schedule.title}": ${describeRule(schedule.rule)} (${schedule.timezone}).${first}${allowed} You can pause or change it under Scheduling in this agent's panel.`;
}
