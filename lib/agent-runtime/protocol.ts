import type { ScheduleProposal, ScheduleProposalOutcome } from "@/lib/schedules/rule";
import type { WidgetProposal, WidgetProposalOutcome } from "@/lib/widgets/spec";

/** The chat route's wire format, shared with the browser. Add event types here as tools arrive. */

export type AgentChatMessage = {
  role: "user" | "agent";
  content: string;
  /** File names attached to the message. */
  attachments?: string[];
};

/** One section of a result card. Cards are made of data only, so a model can't put markup or scripts in the page. */
export type ResultBlock =
  | { kind: "list"; items: { title: string; subtitle: string | null; meta: string | null; url: string | null; ref: string | null }[] }
  | { kind: "fields"; fields: { label: string; value: string }[] }
  | { kind: "table"; columns: string[]; rows: string[][] }
  | { kind: "text"; text: string };

/** Structured results from a connected app, drawn as a card in the chat. `ref` is an id kept for follow-ups and isn't displayed. */
export type ResultCard = { title: string; summary: string | null; app: string | null; blocks: ResultBlock[] };

/** Something a scheduled run sent or changed. `ok` is null if the connection dropped and the outcome is unknown. */
export type ActionTaken = { app: string; action: string; fields: { label: string; value: string }[]; ok: boolean | null; error: string | null };

/** What happens during a run. `label` describes a tool call for display, such as `Web search: best laptops`. */
export type AgentRunEvent =
  | { type: "text"; delta: string }
  | { type: "tool"; label: string }
  /** The agent needs the user to sign in to a site in its browser. */
  | { type: "login_required"; url: string; reason: string }
  /** The agent handed work to a background task. */
  | { type: "task_started"; taskId: string; title: string }
  /** The agent needs an app the user hasn't connected, or whose connection has expired. */
  | { type: "app_connect"; app: string; reason: string; reconnect: boolean }
  /** The agent wants to change something in an app. Runs only if the user approves. `token` never goes to the model. `expiresAt` (ISO) is when an unanswered card stops working. */
  | { type: "app_approval"; id: string; app: string; action: string; slug: string; reason: string; fields: { label: string; value: string }[]; token: string; expiresAt: string }
  | { type: "result_card"; card: ResultCard }
  /** The agent thinks a widget would help, and asks first. */
  | { type: "widget_offer"; title: string; reason: string }
  /** Two designs for the user to pick from. */
  | { type: "widget_designs"; proposal: WidgetProposal }
  /** A schedule for the user to check, change and confirm. */
  | { type: "schedule_proposal"; proposal: ScheduleProposal }
  /** A widget has new data on the server. */
  | { type: "widget_updated"; widgetId: string }
  /** A scheduled run did something the user confirmed in advance. Saved with the run, and never sent to the browser. */
  | { type: "action_taken"; taken: ActionTaken }
  /** The run read an app or a signed-in site. Saved with the reply, and not sent to the browser. */
  | { type: "private_data" }
  /** Sent at the end of a reply. The chat sends it back with the history so a reply that resumes doesn't redo the work. Not displayed. */
  | { type: "work_log"; text: string };

/** One JSON object per line of the response body. The work log stays on the server, which saves it with the reply. */
export type AgentStreamEvent = Exclude<AgentRunEvent, { type: "work_log" | "private_data" | "action_taken" }> | { type: "error"; message: string } | { type: "done" };

export type LoginRequest = { url: string; reason: string };

export type AppApproval = Omit<Extract<AgentRunEvent, { type: "app_approval" }>, "type">;

/** How an approval card was answered. Without one, the card is still waiting. `ok` is null if the outcome is unknown. */
export type ApprovalOutcome =
  | { status: "approved"; ok: boolean | null; message: string | null }
  | { status: "declined" }
  | { status: "expired" };

export type ChatCard =
  | { kind: "connect"; app: string; reason: string; reconnect: boolean }
  | { kind: "approval"; approval: AppApproval; outcome?: ApprovalOutcome }
  | { kind: "result"; card: ResultCard }
  | { kind: "widget_offer"; title: string; reason: string }
  | { kind: "widget_designs"; proposal: WidgetProposal; outcome?: WidgetProposalOutcome }
  | { kind: "schedule"; proposal: ScheduleProposal; outcome?: ScheduleProposalOutcome };

/** Stands in for a saved card that can't be drawn (`readViewCards`). It has no data and no actions. */
export type UnreadableCard = { kind: "unreadable" };

/** What a reply is made of so far. */
export type ReplyParts = { content: string; steps: string[]; logins: LoginRequest[]; cards: ChatCard[]; workLog?: string; touchedPrivateData?: boolean };

export const EMPTY_REPLY: ReplyParts = { content: "", steps: [], logins: [], cards: [] };

/** Adds one event to a reply. The browser uses this to show the reply, and the server to save the same thing. */
export function applyRunEvent(reply: ReplyParts, event: AgentRunEvent): ReplyParts {
  switch (event.type) {
    case "text":
      return { ...reply, content: reply.content + event.delta };
    case "tool":
      return {
        ...reply,
        // Keeps text from before and after the tool call from running together.
        content: reply.content && !reply.content.endsWith("\n") ? `${reply.content}\n\n` : reply.content,
        steps: [...reply.steps, event.label],
      };
    case "login_required":
      return { ...reply, logins: [...reply.logins, { url: event.url, reason: event.reason }] };
    case "app_connect":
      return { ...reply, cards: [...reply.cards, { kind: "connect", app: event.app, reason: event.reason, reconnect: event.reconnect }] };
    case "app_approval":
      return { ...reply, cards: [...reply.cards, { kind: "approval", approval: event }] };
    case "result_card":
      return { ...reply, cards: [...reply.cards, { kind: "result", card: event.card }] };
    case "widget_offer":
      return { ...reply, cards: [...reply.cards, { kind: "widget_offer", title: event.title, reason: event.reason }] };
    case "widget_designs":
      return { ...reply, cards: [...reply.cards, { kind: "widget_designs", proposal: event.proposal }] };
    case "schedule_proposal":
      return { ...reply, cards: [...reply.cards, { kind: "schedule", proposal: event.proposal }] };
    case "work_log":
      return { ...reply, workLog: event.text };
    case "private_data":
      return { ...reply, touchedPrivateData: true };
    case "action_taken":
    case "task_started":
    case "widget_updated":
      return reply;
  }
}

/** A saved message, as the browser gets it. */
export type ChatMessageView = {
  id: string;
  role: "user" | "agent";
  content: string;
  display?: string;
  attachments: string[];
  steps: string[];
  logins: LoginRequest[];
  cards: (ChatCard | UnreadableCard)[];
  failed: boolean;
};

/** Messages in order, oldest first. `nextCursor` fetches the messages before these, and is null at the start of the conversation. */
export type MessagePage = { messages: ChatMessageView[]; nextCursor: number | null };

/** How a finished background task reads in the conversation. */
export function taskMessageText(task: { title: string; result: string | null; error: string | null; source?: string }) {
  const name = task.source === "schedule" ? "Scheduled task" : "Background task";
  return task.error ? `${name} "${task.title}" failed: ${task.error}` : `${name} "${task.title}" finished:\n\n${task.result}`;
}

/** The sign-in route's stream. `ready` means the page is open and the user can take over. */
export type BrowserLoginEvent = { type: "ready"; liveViewUrl: string } | { type: "error"; message: string } | { type: "ping" };

/** What the panel shows about an agent's browser. `liveViewUrl` gives control of the browser, so only its owner gets it. */
export type BrowserStatus = {
  available: boolean;
  session: { kind: string; liveViewUrl: string; currentUrl: string | null } | null;
  signedInHosts: string[];
};
