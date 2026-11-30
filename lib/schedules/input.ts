import { z } from "zod";
import { schedulePermissionsSchema } from "@/lib/schedules/permissions";
import { scheduleRuleSchema, type ScheduleRule } from "@/lib/schedules/rule";

/** What the schedule form sends. The privacy of the brief isn't in here, because the browser doesn't get to lower it. */
export const scheduleEditsSchema = z.object({
  title: z.string().trim().min(1).max(120),
  brief: z.string().trim().min(1).max(4_000),
  rule: scheduleRuleSchema.transform((rule) => rule as ScheduleRule),
  timezone: z.string().max(64),
  useBrowser: z.boolean(),
  widgetId: z.uuid().nullable(),
  /** Only narrows what the agent offered. See narrowPermissions. */
  permissions: schedulePermissionsSchema,
});
