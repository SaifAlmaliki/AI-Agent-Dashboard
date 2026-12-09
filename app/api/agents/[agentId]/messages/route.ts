import { z } from "zod";
import { clearConversation, getMessagePage } from "@/lib/agent-messages";
import { ownedAgent } from "@/lib/agent-route";

const cursorSchema = z.coerce.number().int().positive().optional();

type Context = { params: Promise<{ agentId: string }> };

/** GET a page of saved messages: the latest ones, or with `?before=` the ones before that cursor. */
export async function GET(request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const before = cursorSchema.safeParse(new URL(request.url).searchParams.get("before") ?? undefined);
  if (!before.success) return Response.json({ error: "Bad cursor." }, { status: 400 });

  const page = await getMessagePage(owned.user.id, owned.agent.id, before.data);
  return Response.json(page, { headers: { "Cache-Control": "no-store" } });
}

/** DELETE starts a new chat: removes every saved message with this agent. */
export async function DELETE(_request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const deleted = await clearConversation({ agentId: owned.agent.id, userId: owned.user.id });
  return Response.json({ deleted }, { headers: { "Cache-Control": "no-store" } });
}
