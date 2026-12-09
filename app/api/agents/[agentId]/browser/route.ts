import { ownedAgent } from "@/lib/agent-route";
import { BrowserError, getBrowserState, isBrowserAvailable, signOutOfAllSites } from "@/lib/agent-runtime/browser/lease";
import type { BrowserStatus } from "@/lib/agent-runtime/protocol";

type Context = { params: Promise<{ agentId: string }> };

/** What the agent's browser is doing and which sites it's signed in to. */
export async function GET(_request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const { row, open } = await getBrowserState(owned.agent.id);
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
export async function DELETE(_request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;
  try {
    await signOutOfAllSites(owned.agent.id);
    return Response.json({ ok: true });
  } catch (err) {
    const message = err instanceof BrowserError ? err.message : "That didn't work. Please try again.";
    return Response.json({ error: message }, { status: 409 });
  }
}
