import { getUserAgent } from "@/lib/agents";
import { getAgentTasks } from "@/lib/agent-tasks";
import { getSession } from "@/lib/session";

/** The agent's latest background tasks, which the chat and the panel poll. */
export async function GET(_request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const { agentId } = await params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return Response.json({ error: "This agent no longer exists." }, { status: 404 });

  return Response.json({ tasks: await getAgentTasks(session.user.id, agent.id) });
}
