import { and, desc, eq, inArray, lt } from "drizzle-orm";
import { agentApprovals, agentMessages, db } from "@/db";
import { openApproval } from "@/lib/agent-runtime/apps/approval";
import type { WidgetProposalOutcome } from "@/lib/widgets/spec";
import { taskMessageText, type AgentChatMessage, type ApprovalOutcome, type ChatCard, type ChatMessageView, type MessagePage, type ReplyParts, type ResultCard } from "@/lib/agent-runtime/protocol";

import { getScheduleOutcomes } from "@/lib/schedules/store";
import { describeRule, type ScheduleProposalOutcome } from "@/lib/schedules/rule";
import { getProposalOutcomes } from "@/lib/widgets/store";

export type MessageOwner = { agentId: string; userId: string };

const PAGE_SIZE = 10;

/** A conversation now lasts as long as the agent, so what the model gets has to be capped or long chats would stop working. */
const MAX_MODEL_MESSAGES = 50;
const MAX_MODEL_CHARS = 200_000;
const MAX_MODEL_MESSAGE_CHARS = 40_000;
/** Work logs are long, so the model only gets the latest few, and only from replies that stopped to wait for the user. */
const MAX_WORK_LOGS = 3;

type MessageRow = typeof agentMessages.$inferSelect;

export async function saveUserMessage(owner: MessageOwner, message: { content: string; attachments?: string[]; display?: string }) {
  await db.insert(agentMessages).values({ ...owner, role: "user", ...message });
}

/** Saves what the agent got done, even if the run failed or the user left partway, then any failure notice after it. */
export async function saveAgentReply(owner: MessageOwner, reply: ReplyParts, failure?: string) {
  const content = reply.content.trimEnd();
  const rows: (typeof agentMessages.$inferInsert)[] = [];
  if (content || reply.steps.length > 0 || reply.logins.length > 0 || reply.cards.length > 0) {
    rows.push({ ...owner, role: "agent", ...reply, content });
  }
  if (failure) rows.push({ ...owner, role: "agent", content: failure, failed: true });
  if (rows.length > 0) await db.insert(agentMessages).values(rows);
}

export async function saveTaskMessage(task: MessageOwner & { title: string; result: string | null; error: string | null; source?: string }, touchedPrivateData = false) {
  const { agentId, userId, error } = task;
  await db.insert(agentMessages).values({ agentId, userId, role: "agent", content: taskMessageText(task), failed: !!error, touchedPrivateData });
}

/** The answers to approval cards, or `expired` for one nobody answered in time. Tokens only go out for cards that can still be approved. */
async function getApprovalOutcomes(rows: MessageRow[], { agentId, userId }: MessageOwner): Promise<Map<string, ApprovalOutcome>> {
  const approvals = rows.flatMap((row) => row.cards.flatMap((card) => (card.kind === "approval" ? [card.approval] : [])));
  if (approvals.length === 0) return new Map();

  const answers = await db
    .select()
    .from(agentApprovals)
    .where(and(inArray(agentApprovals.id, approvals.map(({ id }) => id)), eq(agentApprovals.userId, userId)));

  const outcomes = new Map<string, ApprovalOutcome>();
  for (const { id, decision, ok, message } of answers) {
    outcomes.set(id, decision === "declined" ? { status: "declined" } : { status: "approved", ok, message });
  }
  for (const { id, token } of approvals) {
    if (!outcomes.has(id) && !openApproval(token, userId, agentId)) outcomes.set(id, { status: "expired" });
  }
  return outcomes;
}

function toView(row: MessageRow, outcomes: Map<string, ApprovalOutcome>, proposals: Map<string, WidgetProposalOutcome>, schedules: Map<string, ScheduleProposalOutcome>): ChatMessageView {
  const cards = row.cards.map((card): ChatCard => {
    if (card.kind === "widget_designs") return { ...card, outcome: proposals.get(card.proposal.id) };
    if (card.kind === "schedule") return { ...card, outcome: schedules.get(card.proposal.id) };
    if (card.kind !== "approval") return card;
    const outcome = outcomes.get(card.approval.id);
    return outcome ? { ...card, approval: { ...card.approval, token: "" }, outcome } : card;
  });
  return {
    id: row.id,
    role: row.role === "user" ? "user" : "agent",
    content: row.content,
    display: row.display ?? undefined,
    attachments: row.attachments,
    steps: row.steps,
    logins: row.logins,
    cards,
    failed: row.failed,
  };
}

/** The latest messages, or the ones just before the cursor. The owner is part of the query, so another user's agent gives an empty page. */
export async function getMessagePage(userId: string, agentId: string, before?: number): Promise<MessagePage> {
  const rows = await db
    .select()
    .from(agentMessages)
    .where(and(eq(agentMessages.agentId, agentId), eq(agentMessages.userId, userId), before === undefined ? undefined : lt(agentMessages.seq, before)))
    .orderBy(desc(agentMessages.seq))
    .limit(PAGE_SIZE + 1);

  const page = rows.slice(0, PAGE_SIZE).reverse();
  const [outcomes, proposals, schedules] = await Promise.all([
    getApprovalOutcomes(page, { agentId, userId }),
    getProposalOutcomes(page.flatMap((row) => row.cards.flatMap((card) => (card.kind === "widget_designs" ? [card.proposal.id] : []))), userId),
    getScheduleOutcomes(page.flatMap((row) => row.cards.flatMap((card) => (card.kind === "schedule" && card.proposal.target === "task" ? [card.proposal.id] : []))), userId),
  ]);
  return {
    messages: page.map((row) => toView(row, outcomes, proposals, schedules)),
    nextCursor: rows.length > PAGE_SIZE ? page[0].seq : null,
  };
}

/** A card as plain text, so the model can see in later turns what the user was shown. */
function resultCardAsText(card: ResultCard): string {
  return `[Card shown to the user: ${JSON.stringify(card)}]`;
}

function cardAsText(card: ChatCard): string[] {
  switch (card.kind) {
    case "result":
      return [resultCardAsText(card.card)];
    case "widget_offer":
      return [`[You showed a card asking whether the user wants a widget for: ${card.title}.]`];
    case "widget_designs":
      return [
        card.proposal.edit
          ? `[You showed a proposed change to the widget "${card.proposal.title}" (${card.proposal.designs.map(({ name }) => name).join(", ")}). Only the user can apply it, on the card.]`
          : `[You showed ${card.proposal.designs.length} widget designs for "${card.proposal.title}": ${card.proposal.designs.map(({ name }) => name).join(", ")}. The user picks on the card.]`,
      ];
    case "schedule":
      return [
        card.proposal.target === "widget"
          ? `[You showed the update schedule of the widget "${card.proposal.title}": ${describeRule(card.proposal.rule)}, ${card.proposal.timezone}. The user can change it on the card.]`
          : `[You showed a form to schedule "${card.proposal.title}": ${describeRule(card.proposal.rule)}, ${card.proposal.timezone}. It isn't scheduled until the user confirms on the card, and they may change the details.]`,
      ];
    default:
      return [];
  }
}

const waitedForUser = ({ cards, logins }: MessageRow) => logins.length > 0 || cards.some((card) => card.kind !== "result");

/**
 * The conversation as the model gets it, built from the saved messages: the latest ones that fit, oldest first.
 * The model can't remember a card otherwise, so result cards go along as text, or follow-ups like "open the second one" would fail.
 */
export async function getModelHistory(userId: string, agentId: string): Promise<AgentChatMessage[]> {
  const rows = await db
    .select()
    .from(agentMessages)
    .where(and(eq(agentMessages.agentId, agentId), eq(agentMessages.userId, userId), eq(agentMessages.failed, false)))
    .orderBy(desc(agentMessages.seq))
    .limit(MAX_MODEL_MESSAGES);

  const withWorkLog = new Set(rows.filter((row) => row.workLog && waitedForUser(row)).slice(0, MAX_WORK_LOGS));

  const history: AgentChatMessage[] = [];
  let chars = 0;
  // Newest first, so the budget goes to the most recent messages.
  for (const row of rows) {
    const shown = row.cards.flatMap(cardAsText);
    const content = [row.content, ...shown, withWorkLog.has(row) ? row.workLog : undefined].filter(Boolean).join("\n\n").slice(0, MAX_MODEL_MESSAGE_CHARS);
    if (row.role === "agent" && !content) continue;
    chars += content.length;
    if (chars > MAX_MODEL_CHARS) break;
    history.unshift({ role: row.role === "user" ? "user" : "agent", content, attachments: row.attachments });
  }

  // Some providers require a conversation to begin with the user.
  while (history[0]?.role === "agent") history.shift();
  return history;
}

/** True if a reply still in the model's view read private data. The run-level guard starts over with each message, so it can't tell. */
export async function historyHasPrivateData(userId: string, agentId: string): Promise<boolean> {
  const rows = await db
    .select({ touched: agentMessages.touchedPrivateData })
    .from(agentMessages)
    .where(and(eq(agentMessages.agentId, agentId), eq(agentMessages.userId, userId)))
    .orderBy(desc(agentMessages.seq))
    .limit(MAX_MODEL_MESSAGES);
  return rows.some((row) => row.touched);
}

/** Takes the one answer an approval gets. False means it was already answered, so nothing may run. */
export async function claimApproval(id: string, owner: MessageOwner, decision: "approved" | "declined"): Promise<boolean> {
  const claimed = await db.insert(agentApprovals).values({ id, ...owner, decision }).onConflictDoNothing().returning({ id: agentApprovals.id });
  return claimed.length > 0;
}

export async function recordApprovalResult(id: string, result: { ok: boolean; message: string }) {
  await db.update(agentApprovals).set(result).where(eq(agentApprovals.id, id));
}

/**
 * Starts a new conversation by deleting every saved message with this agent, so the model's history starts empty too.
 * Approval records stay: they keep each card's sealed token single-use. Widgets, schedules and tasks are untouched.
 */
export async function clearConversation({ agentId, userId }: MessageOwner): Promise<number> {
  const deleted = await db
    .delete(agentMessages)
    .where(and(eq(agentMessages.agentId, agentId), eq(agentMessages.userId, userId)))
    .returning({ id: agentMessages.id });
  return deleted.length;
}
