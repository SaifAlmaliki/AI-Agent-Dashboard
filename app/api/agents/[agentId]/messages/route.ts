import { z } from "zod";
import { ownedAgent } from "@/lib/agent-route";
import { orFailure, tryApi } from "@/lib/api/client";
import { clearConversation, getMessagePage } from "@/lib/api/conversation";

const cursorSchema = z.coerce.number().int().optional();
const BAD_CURSOR = "Bad cursor.";

type Context = { params: Promise<{ agentId: string }> };

/** GET a page of saved messages: the latest ones, or with `?before=` the ones before that cursor. */
export async function GET(request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const before = cursorSchema.safeParse(new URL(request.url).searchParams.get("before") ?? undefined);
  if (!before.success) return Response.json({ error: BAD_CURSOR }, { status: 400 });

  const page = await tryApi(() => getMessagePage(owned.auth, owned.agent.id, before.data));
  // rca-api owns what a cursor may be, and answers 422 for the rest.
  if (!page.ok) return Response.json({ error: page.status === 422 ? BAD_CURSOR : page.message }, { status: page.status === 422 ? 400 : page.status });
  return Response.json(page.value, { headers: { "Cache-Control": "no-store" } });
}

/** DELETE starts a new chat: removes every saved message with this agent. */
export async function DELETE(_request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const deleted = await orFailure(() => clearConversation(owned.auth, owned.agent.id));
  if (deleted instanceof Response) return deleted;
  return Response.json({ deleted }, { headers: { "Cache-Control": "no-store" } });
}
