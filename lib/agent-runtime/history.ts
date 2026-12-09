import { describeRule } from "../schedules/rule.ts";
import type { AgentChatMessage, ChatCard, LoginRequest, ResultCard } from "./protocol.ts";

/** A conversation now lasts as long as the agent, so what the model gets has to be capped or long chats would stop working. */
const MAX_MODEL_CHARS = 200_000;
const MAX_MODEL_MESSAGE_CHARS = 40_000;
/** Work logs are long, so the model only gets the latest few, and only from replies that stopped to wait for the user. */
const MAX_WORK_LOGS = 3;

/** A saved message as rca-api hands it over for the model (`GET /v1/agents/{id}/model-context`). */
export type ModelRow = {
  role: "user" | "agent";
  content: string;
  attachments: string[];
  logins: LoginRequest[];
  cards: ChatCard[];
  workLog: string | null;
  failed: boolean;
};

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

const waitedForUser = ({ cards, logins }: ModelRow) => logins.length > 0 || cards.some((card) => card.kind !== "result");

/**
 * The conversation as the model gets it, built from the saved messages (`rows`, newest first, none of them failed): the
 * latest ones that fit, oldest first. The model can't remember a card otherwise, so result cards go along as text, or
 * follow-ups like "open the second one" would fail.
 */
export function buildModelHistory(rows: ModelRow[]): AgentChatMessage[] {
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
