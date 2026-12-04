import { z } from "zod";
import { getModelHistory, historyHasPrivateData, saveAgentReply, saveUserMessage } from "@/lib/agent-messages";
import { getUserAgent } from "@/lib/agents";
import { describeRunError } from "@/lib/agent-runtime/errors";
import { applyRunEvent, EMPTY_REPLY, type AgentStreamEvent } from "@/lib/agent-runtime/protocol";
import { streamAgentReply } from "@/lib/agent-runtime/run";
import { MAX_CHAT_FILES, prepareChatFiles } from "@/lib/chat-files";
import { getSession } from "@/lib/session";
import { isValidTimeZone } from "@/lib/widgets/format";

const bodySchema = z
  .object({
    content: z.string().max(40_000),
    attachments: z.array(z.string().max(255)).max(MAX_CHAT_FILES).optional(),
    /** PDF or text file bytes for this turn only. The database keeps the name. */
    files: z
      .array(z.object({ name: z.string().min(1).max(255), data: z.string().min(1).max(2_800_000) }))
      .max(MAX_CHAT_FILES)
      .optional(),
    /** What the chat shows instead of `content`, such as "Approved: Gmail: Send email". */
    display: z.string().max(1_000).optional(),
    useBrowser: z.boolean().optional(),
    /** The browser's IANA timezone, so a widget's "every morning" means the user's morning. */
    timezone: z.string().max(64).optional(),
  })
  .refine(({ content, attachments, files }) => content.trim() || !!attachments?.length || !!files?.length);

/** On platforms that cap request time. Must cover the longest chat run, which browser steps can stretch out. */
export const maxDuration = 600;

/**
 * Saves the user's message, runs the agent on the saved conversation, and streams its reply as newline-delimited JSON.
 * The reply is saved before the stream closes, so the next message always finds it in the history.
 */
export async function POST(request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const { agentId } = await params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return Response.json({ error: "This agent no longer exists." }, { status: 404 });

  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!body.success) return Response.json({ error: "That message couldn't be sent." }, { status: 400 });

  const owner = { agentId: agent.id, userId: session.user.id };
  const { content, attachments, files, display, useBrowser, timezone } = body.data;
  const prepared = prepareChatFiles(files ?? []);
  if (!prepared.ok) return Response.json({ error: prepared.error }, { status: 400 });
  const names = prepared.files.length > 0 ? prepared.files.map((file) => file.name) : attachments;
  const signal = request.signal;

  let history;
  let priorPrivateData = false;
  try {
    await saveUserMessage(owner, { content, attachments: names, display });
    [history, priorPrivateData] = await Promise.all([getModelHistory(owner.userId, owner.agentId), historyHasPrivateData(owner.userId, owner.agentId)]);
  } catch (err) {
    console.error("Couldn't save a chat message", err);
    return Response.json({ error: "That message couldn't be saved. Please try again." }, { status: 500 });
  }

  const encoder = new TextEncoder();

  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (event: AgentStreamEvent) => controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`));
      let saved = EMPTY_REPLY;
      let failure: string | undefined;
      try {
        const latestUser = history.findLastIndex((message) => message.role === "user");
        const modelHistory =
          prepared.files.length > 0 && latestUser >= 0
            ? history.map((message, index) => (index === latestUser ? { ...message, files: prepared.files } : message))
            : history;
        const reply = streamAgentReply(agent, modelHistory, signal, {
          mode: "chat",
          source: "chat",
          useBrowser: useBrowser ?? true,
          priorPrivateData,
          timezone: timezone && isValidTimeZone(timezone) ? timezone : undefined,
        });
        for await (const event of reply) {
          saved = applyRunEvent(saved, event);
          if (event.type !== "work_log" && event.type !== "private_data" && event.type !== "action_taken") send(event);
        }
        if (!signal.aborted && !saved.content && saved.cards.length === 0) failure = "The model didn't return a reply. Please try again.";
      } catch (err) {
        // A closed tab aborts the run, and there is nobody left to tell. What it did so far is still saved below.
        if (!signal.aborted) failure = describeRunError(err, agent.id);
      }

      // Not tied to `signal`, because a closed tab is exactly when this has to work.
      await saveAgentReply(owner, saved, failure).catch((err) => console.error("Couldn't save an agent reply", err));

      if (signal.aborted) return;
      try {
        send(failure ? { type: "error", message: failure } : { type: "done" });
        controller.close();
      } catch {
        // The reader went away between the check and the send.
      }
    },
  });

  return new Response(stream, {
    headers: { "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-store, no-transform" },
  });
}
