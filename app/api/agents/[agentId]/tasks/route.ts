import { ownedAgent } from "@/lib/agent-route";
import { orFailure } from "@/lib/api/client";
import { listTasks } from "@/lib/api/tasks";

/** The agent's latest background tasks, which the chat and the panel poll. A pure read: nothing about a task changes here. */
export async function GET(_request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const tasks = await orFailure(() => listTasks(owned.auth, owned.agent.id));
  return tasks instanceof Response ? tasks : Response.json({ tasks });
}
