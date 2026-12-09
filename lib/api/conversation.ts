// Server-only: the chat history and approval endpoints of rca-api. Import from Server Components and route handlers.
// (The texts shared with client components are in ./messages.ts.)
import { api, ApiError, expectOk, type ApiAuth } from "./client.ts";
import type { components } from "./types.ts";
import type { ModelRow } from "../agent-runtime/history.ts";
import { taskMessageText, type ChatMessageView, type MessagePage, type ReplyParts } from "../agent-runtime/protocol.ts";
import { readViewCards } from "../agent-runtime/read-card.ts";

type MessageIn = components["schemas"]["MessageIn"];

/** What rca-api needs of a message that the caller doesn't give: nothing attached, shown, failed or private. */
const message = (item: Pick<MessageIn, "role" | "content"> & Partial<MessageIn>): MessageIn => ({
  attachments: [],
  steps: [],
  logins: [],
  cards: [],
  failed: false,
  touchedPrivateData: false,
  ...item,
});

const save = async (auth: ApiAuth, agentId: string, items: MessageIn[]) =>
  expectOk(await api(auth, "post", "/v1/agents/{id}/messages", { params: { id: agentId }, body: { items } }));

/** Saves what the user sent. Throws an ApiError when rca-api can't save it. */
export const saveUserMessage = (auth: ApiAuth, agentId: string, { content, attachments, display }: { content: string; attachments?: string[]; display?: string }) =>
  save(auth, agentId, [message({ role: "user", content, attachments, display })]);

/** Saves what the agent got done, even if the run failed or the user left partway, then any failure notice after it. */
export async function saveAgentReply(auth: ApiAuth, agentId: string, reply: ReplyParts, failure?: string): Promise<void> {
  const content = reply.content.trimEnd();
  const items: MessageIn[] = [];
  if (content || reply.steps.length > 0 || reply.logins.length > 0 || reply.cards.length > 0) {
    items.push(message({ role: "agent", ...reply, content }));
  }
  if (failure) items.push(message({ role: "agent", content: failure, failed: true }));
  if (items.length > 0) await save(auth, agentId, items);
}

/** How a finished background task reads in the conversation (until `finish` itself saves it, Task 12). */
export const saveTaskMessage = (auth: ApiAuth, task: { agentId: string; title: string; result: string | null; error: string | null; source?: string }, touchedPrivateData = false) =>
  save(auth, task.agentId, [message({ role: "agent", content: taskMessageText(task), failed: !!task.error, touchedPrivateData })]);

/**
 * The latest messages, or with `before` the ones before that cursor, with the answers to their cards. rca-api hands a card
 * that no longer fits on as it was stored, so every card is checked here (`readViewCards`) and an unreadable one becomes
 * a placeholder: the chat never draws a card it can't trust.
 */
export async function getMessagePage(auth: ApiAuth, agentId: string, before?: number): Promise<MessagePage> {
  const page = expectOk(await api(auth, "get", "/v1/agents/{id}/messages", { params: { id: agentId }, query: { before } }));
  return { messages: page.messages.map((message) => ({ ...message, cards: readViewCards(message.cards) }) as ChatMessageView), nextCursor: page.nextCursor };
}

/** The rows the model's history is built from (`buildModelHistory`), and whether a reply in them read private data. */
export async function getModelContext(auth: ApiAuth, agentId: string): Promise<{ messages: ModelRow[]; priorPrivateData: boolean }> {
  const context = expectOk(await api(auth, "get", "/v1/agents/{id}/model-context", { params: { id: agentId } }));
  return context as unknown as { messages: ModelRow[]; priorPrivateData: boolean };
}

/** Starts a new conversation: deletes every saved message with this agent and says how many there were. */
export async function clearConversation(auth: ApiAuth, agentId: string): Promise<number> {
  return expectOk(await api(auth, "delete", "/v1/agents/{id}/messages", { params: { id: agentId } })).deleted;
}

/** Takes the one answer an approval gets. False means it was already answered, so nothing may run. */
export async function claimApproval(auth: ApiAuth, agentId: string, cardId: string, decision: "approved" | "declined"): Promise<boolean> {
  const result = await api(auth, "post", "/v1/agents/{id}/approvals/{cardId}/claim", { params: { id: agentId, cardId }, body: { decision } });
  if (result.ok) return true;
  if (result.status === 409 && result.code === "already_answered") return false;
  throw new ApiError(result);
}

export const recordApprovalResult = async (auth: ApiAuth, agentId: string, cardId: string, result: { ok: boolean; message: string }) =>
  expectOk(await api(auth, "post", "/v1/agents/{id}/approvals/{cardId}/result", { params: { id: agentId, cardId }, body: result }));
