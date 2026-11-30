import { z } from "zod";
import { clearConversation, getMessagePage } from "@/lib/agent-messages";
import { getUserAgent } from "@/lib/agents";
import { getSession } from "@/lib/session";

const cursorSchema = z.coerce.number().int().positive().optional();

type Context = { params: Promise<{ agentId: string }> };

async function ownedAgent({ params }: Context) {
  const session = await getSession();
  if (!session) return { error: Response.json({ error: "Please sign in again." }, { status: 401 }) };

  const { agentId } = await params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return { error: Response.json({ error: "This agent no longer exists." }, { status: 404 }) };
  return { userId: session.user.id, agent };
}

/** GET a page of saved messages: the latest ones, or with `?before=` the ones before that cursor. */
export async function GET(request: Request, context: Context) {
  const owned = await ownedAgent(context);
  if ("error" in owned) return owned.error;

  const before = cursorSchema.safeParse(new URL(request.url).searchParams.get("before") ?? undefined);
  if (!before.success) return Response.json({ error: "Bad cursor." }, { status: 400 });

  const page = await getMessagePage(owned.userId, owned.agent.id, before.data);
  return Response.json(page, { headers: { "Cache-Control": "no-store" } });
}

/** DELETE starts a new chat: removes every saved message with this agent. */
export async function DELETE(_request: Request, context: Context) {
  const owned = await ownedAgent(context);
  if ("error" in owned) return owned.error;

  const deleted = await clearConversation({ agentId: owned.agent.id, userId: owned.userId });
  return Response.json({ deleted }, { headers: { "Cache-Control": "no-store" } });
}
