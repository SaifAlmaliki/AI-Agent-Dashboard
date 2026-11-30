import { getUserAgent } from "@/lib/agents";
import { BrowserError, getBrowserState, isBrowserAvailable, signOutOfAllSites } from "@/lib/agent-runtime/browser/lease";
import type { BrowserStatus } from "@/lib/agent-runtime/protocol";
import { getSession } from "@/lib/session";

type Context = { params: Promise<{ agentId: string }> };

async function findOwnedAgent(context: Context) {
  const session = await getSession();
  if (!session) return { error: Response.json({ error: "Please sign in again." }, { status: 401 }) };
  const { agentId } = await context.params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return { error: Response.json({ error: "This agent no longer exists." }, { status: 404 }) };
  return { agent };
}

/** What the agent's browser is doing and which sites it's signed in to. */
export async function GET(_request: Request, context: Context) {
  const { agent, error } = await findOwnedAgent(context);
  if (!agent) return error;

  const { row, open } = await getBrowserState(agent.id);
  const status: BrowserStatus = {
    available: isBrowserAvailable(),
    session:
      open && row?.liveViewUrl
        ? { kind: row.sessionKind ?? "agent", liveViewUrl: row.liveViewUrl, currentUrl: row.currentUrl }
        : null,
    signedInHosts: row?.signedInHosts ?? [],
  };
  return Response.json(status, { headers: { "Cache-Control": "no-store" } });
}

/** Signs the agent's browser out of every site. */
export async function DELETE(_request: Request, context: Context) {
  const { agent, error } = await findOwnedAgent(context);
  if (!agent) return error;
  try {
    await signOutOfAllSites(agent.id);
    return Response.json({ ok: true });
  } catch (err) {
    const message = err instanceof BrowserError ? err.message : "That didn't work. Please try again.";
    return Response.json({ error: message }, { status: 409 });
  }
}
