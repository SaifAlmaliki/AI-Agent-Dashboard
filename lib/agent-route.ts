import { MISSING_AGENT, getUserAgent, type Agent } from "@/lib/api/agents";
import { orFailure, type ApiAuth } from "@/lib/api/client";
import { routeSession, type AuthUser } from "@/lib/session";

/**
 * For the routes of one agent: the signed-in user, their bearer and the agent, or the ready JSON `Response` (what
 * `routeSession` answers, or 404 when the agent isn't theirs). `if (owned instanceof Response) return owned;`
 */
export async function ownedAgent(agentId: string): Promise<{ user: AuthUser; auth: ApiAuth; agent: Agent } | Response> {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const agent = await orFailure(() => getUserAgent(session.auth, agentId));
  if (agent instanceof Response) return agent;
  if (!agent) return Response.json({ error: MISSING_AGENT }, { status: 404 });
  return { ...session, agent };
}
