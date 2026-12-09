import { MISSING_AGENT, getUserAgent, type Agent } from "@/lib/api/agents";
import { orFailure, type ApiAuth } from "@/lib/api/client";
import { getApiAuth, sessionOrFailure, type AuthUser } from "@/lib/session";

/**
 * For the routes of one agent: the signed-in user, their bearer and the agent, or the ready JSON `Response` (401 signed
 * out, 404 when the agent isn't theirs, rca-api's status when it can't answer). `if (owned instanceof Response) return owned;`
 */
export async function ownedAgent(agentId: string): Promise<{ user: AuthUser; auth: ApiAuth; agent: Agent } | Response> {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  const auth = await getApiAuth();
  if (!session || !auth) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const agent = await orFailure(() => getUserAgent(auth, agentId));
  if (agent instanceof Response) return agent;
  if (!agent) return Response.json({ error: MISSING_AGENT }, { status: 404 });
  return { user: session.user, auth, agent };
}
