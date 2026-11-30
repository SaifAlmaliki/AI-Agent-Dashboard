import { tool } from "@openai/agents";
import { z } from "zod";

export const currentTimeTool = tool({
  name: "current_time",
  description: "Get the current date and time, in UTC or in any IANA time zone. Use it for anything that depends on the exact time.",
  parameters: z.object({
    timezone: z.string().nullable().describe("IANA time zone, such as Asia/Kolkata or America/New_York. Null means UTC."),
  }),
  execute: ({ timezone }) => {
    const now = new Date();
    const timeZone = timezone?.trim() || "UTC";
    try {
      const local = new Intl.DateTimeFormat("en-US", {
        timeZone,
        dateStyle: "full",
        timeStyle: "long",
      }).format(now);
      return `${local} (${timeZone}). UTC: ${now.toISOString()}`;
    } catch {
      return `"${timeZone}" isn't a valid IANA time zone. Try a name like Europe/Paris.`;
    }
  },
});
