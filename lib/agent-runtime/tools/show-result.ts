import { tool } from "@openai/agents";
import { z } from "zod";
import type { AgentRunEvent, ResultBlock, ResultCard } from "@/lib/agent-runtime/protocol";
import { getApp, findApp } from "@/lib/apps/catalog";

const MAX_ITEMS = 50;
const MAX_ROWS = 50;
const MAX_COLUMNS = 8;
const MAX_FIELDS = 30;

const short = (value: string, max = 300) => value.slice(0, max);
const shortOrNull = (value: string | null, max = 300) => (value?.trim() ? value.slice(0, max) : null);

/** Only web links become clickable, so a model can't write a script link. */
function safeUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

const blockSchema = z.union([
  z.object({
    kind: z.literal("list"),
    items: z.array(
      z.object({
        title: z.string(),
        subtitle: z.string().nullable().describe("A second line, such as the sender or a short preview."),
        meta: z.string().nullable().describe("A brief detail on the right, such as a date or status."),
        url: z.string().nullable().describe("A link to this item in the app, only if the data has one."),
        ref: z.string().nullable().describe("The item's id for follow-up requests. Not displayed."),
      }),
    ),
  }),
  z.object({ kind: z.literal("fields"), fields: z.array(z.object({ label: z.string(), value: z.string() })) }),
  z.object({ kind: z.literal("table"), columns: z.array(z.string()), rows: z.array(z.array(z.string())) }),
  z.object({ kind: z.literal("text"), text: z.string() }),
]);

function cleanBlock(block: z.infer<typeof blockSchema>): ResultBlock {
  switch (block.kind) {
    case "list":
      return {
        kind: "list",
        items: block.items.slice(0, MAX_ITEMS).map((item) => ({
          title: short(item.title),
          subtitle: shortOrNull(item.subtitle, 500),
          meta: shortOrNull(item.meta, 80),
          url: safeUrl(item.url),
          ref: shortOrNull(item.ref, 200),
        })),
      };
    case "fields":
      return { kind: "fields", fields: block.fields.slice(0, MAX_FIELDS).map(({ label, value }) => ({ label: short(label, 80), value: short(value, 2000) })) };
    case "table": {
      const columns = block.columns.slice(0, MAX_COLUMNS).map((column) => short(column, 80));
      return { kind: "table", columns, rows: block.rows.slice(0, MAX_ROWS).map((row) => row.slice(0, columns.length).map((cell) => short(cell))) };
    }
    case "text":
      return { kind: "text", text: short(block.text, 4000) };
  }
}

export function createShowResultTool(emit: (event: AgentRunEvent) => void) {
  return tool({
    name: "show_result",
    description:
      "Show the user a clean card with results from a connected app, such as emails, events, issues, files or records. Use it whenever you have app data to present, instead of writing the data out in your reply. Use a list for items, fields for one record's details, a table to compare, and text for a short note.",
    parameters: z.object({
      title: z.string().describe("A short heading, such as: Latest emails."),
      summary: z.string().nullable().describe("The answer in one sentence, such as: 3 unread, 1 needs a reply today. Null if not useful."),
      app: z.string().nullable().describe("The app's name the data came from. Null if none."),
      blocks: z.array(blockSchema).describe("The card's sections, in order."),
    }),
    execute: async ({ title, summary, app, blocks }) => {
      if (blocks.length === 0) return JSON.stringify({ ok: false, code: "empty_card", message: "The card needs at least one section.", next: "Add a section, or write your answer in the reply." });
      const card: ResultCard = {
        title: short(title, 120),
        summary: shortOrNull(summary, 400),
        app: (app && (findApp(app)?.slug ?? getApp(app)?.slug)) || null,
        blocks: blocks.slice(0, 6).map(cleanBlock),
      };
      emit({ type: "result_card", card });
      return JSON.stringify({ ok: true, shown: true, next: "The user can see this card. Don't repeat its contents. Add at most one short sentence, such as a next step." });
    },
  });
}
