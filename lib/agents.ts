import { desc, eq } from "drizzle-orm";
import { cache } from "react";
import { agents, db } from "@/db";

/**
 * All of the user's agents, newest first so a new agent is visible right away. Deduped per request.
 */
export const getUserAgents = cache(async (userId: string) => {
  return db.query.agents.findMany({
    where: eq(agents.userId, userId),
    orderBy: desc(agents.createdAt),
  });
});

/** One of the user's agents. Searches their own list, so a malformed or foreign id just returns undefined. */
export async function getUserAgent(userId: string, agentId: string) {
  const userAgents = await getUserAgents(userId);
  return userAgents.find((agent) => agent.id === agentId);
}
