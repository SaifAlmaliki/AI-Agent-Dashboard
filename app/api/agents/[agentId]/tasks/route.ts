import { ownedAgent } from "@/lib/agent-route";
import { getAgentTasks } from "@/lib/agent-tasks";

/** The agent's latest background tasks, which the chat and the panel poll. */
export async function GET(_request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  return Response.json({ tasks: await getAgentTasks(owned.auth, owned.user.id, owned.agent.id) });
}
