import { z } from "zod";
import { INTERVAL_MINUTES, normalizeRule, scheduleRuleSchema, type ScheduleRule } from "@/lib/schedules/rule";

/**
 * A rule as the model writes it. It's one flat object rather than a union, because connected providers
 * handle unions in tool schemas unevenly. Fields a frequency doesn't use are null or empty.
 */
export const modelScheduleSchema = z.object({
  frequency: z.enum(["once", "every", "daily", "weekly", "monthly"]),
  every_minutes: z.number().nullable().describe(`For "every": one of ${INTERVAL_MINUTES.join(", ")}. Otherwise null.`),
  times: z.array(z.string()).describe('24-hour HH:MM in the user\'s timezone. For "daily", one to four times, such as ["08:00","18:00"] for twice a day. For "once", "weekly" and "monthly", one time. Empty for "every".'),
  date: z.string().nullable().describe('For "once": YYYY-MM-DD. Otherwise null.'),
  days_of_week: z.array(z.number()).describe('For "weekly": 0 is Sunday and 6 is Saturday. Otherwise empty.'),
  day_of_month: z.number().nullable().describe('For "monthly": 1 to 28. Otherwise null.'),
});

/** The rule the model meant, or undefined if it doesn't make one. */
export function ruleFromModel(input: z.infer<typeof modelScheduleSchema>): ScheduleRule | undefined {
  const time = input.times[0];
  const candidate =
    input.frequency === "once"
      ? { kind: "once", date: input.date, time }
      : input.frequency === "every"
        ? { kind: "interval", minutes: input.every_minutes }
        : input.frequency === "daily"
          ? { kind: "daily", times: input.times }
          : input.frequency === "weekly"
            ? { kind: "weekly", days: input.days_of_week, time }
            : { kind: "monthly", day: input.day_of_month, time };
  const parsed = scheduleRuleSchema.safeParse(candidate);
  return parsed.success ? normalizeRule(parsed.data as ScheduleRule) : undefined;
}
