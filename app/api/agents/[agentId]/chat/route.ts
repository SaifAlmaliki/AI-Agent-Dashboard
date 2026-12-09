import { z } from "zod";
import { ownedAgent } from "@/lib/agent-route";
import { describeRunError } from "@/lib/agent-runtime/errors";
import { buildModelHistory } from "@/lib/agent-runtime/history";
import { applyRunEvent, EMPTY_REPLY, type AgentStreamEvent } from "@/lib/agent-runtime/protocol";
import { streamAgentReply } from "@/lib/agent-runtime/run";
import { tryApi } from "@/lib/api/client";
import { getModelContext, saveAgentReply, saveUserMessage } from "@/lib/api/conversation";
import { MAX_CHAT_FILES, prepareChatFiles } from "@/lib/chat-files";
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

const SAVE_FAILED = "That message couldn't be saved. Please try again.";

/** On platforms that cap request time. Must cover the longest chat run, which browser steps can stretch out. */
export const maxDuration = 600;

/**
 * Saves the user's message, runs the agent on the saved conversation, and streams its reply as newline-delimited JSON.
 * The reply is saved before the stream closes, so the next message always finds it in the history.
 */
export async function POST(request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;
  const { auth, agent } = owned;

  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!body.success) return Response.json({ error: "That message couldn't be sent." }, { status: 400 });

  const { content, attachments, files, display, useBrowser, timezone } = body.data;
  const prepared = prepareChatFiles(files ?? []);
  if (!prepared.ok) return Response.json({ error: prepared.error }, { status: 400 });
  const names = prepared.files.length > 0 ? prepared.files.map((file) => file.name) : attachments;
  const signal = request.signal;

  const loaded = await tryApi(async () => {
    await saveUserMessage(auth, agent.id, { content, attachments: names, display });
    const context = await getModelContext(auth, agent.id);
    return { history: buildModelHistory(context.messages), priorPrivateData: context.priorPrivateData };
  }).catch((err) => {
    // Not an answer from rca-api: whatever went wrong while reading the history is the same failure to the user.
    console.error("Couldn't build the chat history", err);
    return { ok: false as const, status: 500, message: SAVE_FAILED };
  });
  if (!loaded.ok) {
    console.error("Couldn't save a chat message", loaded.status, loaded.message);
    const unreachable = loaded.status === 503;
    return Response.json({ error: unreachable ? loaded.message : SAVE_FAILED }, { status: unreachable ? 503 : 500 });
  }
  const { history, priorPrivateData } = loaded.value;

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
          auth,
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
      await saveAgentReply(auth, agent.id, saved, failure).catch((err) => console.error("Couldn't save an agent reply", err));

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
