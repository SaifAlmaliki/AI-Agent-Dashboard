import { ownedAgent } from "@/lib/agent-route";
import { BrowserError, isBrowserAvailable, signOutOfAllSites } from "@/lib/agent-runtime/browser/lease";
import type { BrowserStatus } from "@/lib/agent-runtime/protocol";
import { getBrowserState } from "@/lib/api/browsers";
import { ApiError, expectOk, orFailure, userMessage } from "@/lib/api/client";

type Context = { params: Promise<{ agentId: string }> };

/** What the agent's browser is doing and which sites it's signed in to. */
export async function GET(_request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const state = await orFailure(async () => expectOk(await getBrowserState(owned.auth, owned.agent.id)));
  if (state instanceof Response) return state;
  const status: BrowserStatus = {
    available: isBrowserAvailable(),
    session:
      state.open && state.liveViewUrl
        ? { kind: state.sessionKind ?? "agent", liveViewUrl: state.liveViewUrl, currentUrl: state.currentUrl }
        : null,
    signedInHosts: state.signedInHosts,
  };
  return Response.json(status, { headers: { "Cache-Control": "no-store" } });
}

/** Signs the agent's browser out of every site. */
export async function DELETE(_request: Request, { params }: Context) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;
  try {
    await signOutOfAllSites(owned.auth, owned.agent.id);
    return Response.json({ ok: true });
  } catch (err) {
    if (err instanceof ApiError) return Response.json({ error: userMessage(err) }, { status: err.status });
    const message = err instanceof BrowserError ? err.message : "That didn't work. Please try again.";
    return Response.json({ error: message }, { status: 409 });
  }
}
