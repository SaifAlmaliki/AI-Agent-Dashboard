import { z } from "zod";
import { scheduleRuleSchema } from "../schedules/rule.ts";
import type { ChatCard, UnreadableCard } from "./protocol.ts";

/**
 * Saved cards come back from rca-api as they were stored, and a card that no longer fits is handed on as it is.
 * Every card component trusts its payload, so each card is checked here, once, before the chat draws it. Only what
 * the components read is checked; fields they ignore (and legacy ones such as `cadence`) pass through untouched.
 */

/** What the chat shows where a card can't be read. One place for the words. */
export const UNREADABLE_CARD_NOTE = "This part of the message can't be shown.";

export const UNREADABLE_CARD: UnreadableCard = { kind: "unreadable" };

const text = z.string();
const maybeText = z.string().nullish();
const number = z.number();
const labelled = z.looseObject({ label: text, value: text });

const resultBlock = z.discriminatedUnion("kind", [
  z.looseObject({ kind: z.literal("list"), items: z.array(z.looseObject({ title: text, subtitle: maybeText, meta: maybeText, url: maybeText })) }),
  z.looseObject({ kind: z.literal("fields"), fields: z.array(labelled) }),
  z.looseObject({ kind: z.literal("table"), columns: z.array(text), rows: z.array(z.array(text)) }),
  z.looseObject({ kind: z.literal("text"), text }),
]);

const approvalOutcome = z.discriminatedUnion("status", [
  z.looseObject({ status: z.literal("approved"), ok: z.boolean().nullish(), message: maybeText }),
  z.looseObject({ status: z.literal("declined") }),
  z.looseObject({ status: z.literal("expired") }),
]);

const widgetData = z.looseObject({
  headline: z.looseObject({ label: text, value: text }).nullish(),
  stats: z.array(labelled),
  series: z.looseObject({ points: z.array(z.looseObject({ label: text, value: number })) }).nullish(),
  items: z.array(z.looseObject({ title: text })),
  parts: z.array(z.looseObject({ label: text, value: number })),
  progress: z.looseObject({ value: number, max: number }).nullish(),
  goals: z.array(z.looseObject({ label: text, value: number, max: number })).nullish(),
});

const widgetDesign = z.looseObject({ name: text, theme: text, icon: text, pattern: text });

const permissions = z.looseObject({
  actions: z.array(z.looseObject({ action: text, fixed: z.array(z.looseObject({ name: text, value: text })) })),
  browser: maybeText,
});

const cardSchema = z.discriminatedUnion("kind", [
  z.looseObject({ kind: z.literal("connect"), app: text, reason: text, reconnect: z.boolean() }),
  z.looseObject({
    kind: z.literal("approval"),
    approval: z.looseObject({ id: text, app: text, action: text, reason: text, fields: z.array(labelled), token: text }),
    outcome: approvalOutcome.optional(),
  }),
  z.looseObject({
    kind: z.literal("result"),
    card: z.looseObject({ title: text, summary: maybeText, app: maybeText, blocks: z.array(resultBlock) }),
  }),
  z.looseObject({ kind: z.literal("widget_offer"), title: text, reason: text }),
  z.looseObject({
    kind: z.literal("widget_designs"),
    proposal: z.looseObject({
      id: text,
      title: text,
      subtitle: maybeText,
      data: widgetData,
      designs: z.array(widgetDesign),
      schedule: scheduleRuleSchema.nullish(),
      edit: z.looseObject({ widgetId: text, changes: z.array(text) }).optional(),
    }),
    outcome: z.discriminatedUnion("status", [z.looseObject({ status: z.literal("added"), chosen: z.number().int() }), z.looseObject({ status: z.literal("gone") })]).optional(),
  }),
  z.looseObject({
    kind: z.literal("schedule"),
    proposal: z.looseObject({
      id: text,
      target: z.enum(["task", "widget"]),
      title: text,
      brief: maybeText,
      rule: scheduleRuleSchema,
      timezone: text,
      useBrowser: z.boolean(),
      widgetId: maybeText,
      permissions: permissions.optional(),
      replaces: z.boolean(),
    }),
    outcome: z.discriminatedUnion("status", [z.looseObject({ status: z.literal("confirmed") }), z.looseObject({ status: z.literal("declined") }), z.looseObject({ status: z.literal("gone") })]).optional(),
  }),
]);

/** The card itself (not a copy) when every component can draw it, null otherwise. */
export function readChatCard(value: unknown): ChatCard | null {
  return cardSchema.safeParse(value).success ? (value as ChatCard) : null;
}

/** A saved message's cards in order, with a placeholder where one can't be read. Anything that isn't a list has none. */
export function readViewCards(value: unknown): (ChatCard | UnreadableCard)[] {
  return Array.isArray(value) ? value.map((card) => readChatCard(card) ?? UNREADABLE_CARD) : [];
}
