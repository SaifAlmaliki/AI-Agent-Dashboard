import { eq } from "drizzle-orm";
import { agentSchedules, agents, db, users, widgets } from "@/db";
import { deleteOwnedAgent } from "@/lib/agents-delete";
import { disconnectAllApps, logAppsFailure } from "@/lib/apps/composio";
import { deleteJobSchedules } from "@/lib/schedules/sync";

const BROWSER_WARNING = "Couldn't remove a cloud browser login.";

/**
 * Deletes a user and everything that belongs to them. Outside cleanup (cloud browser logins, Jobs schedules,
 * connected apps) is best effort: a failure is logged and returned as a warning, and the account is deleted regardless.
 */
export async function deleteUser(userId: string): Promise<{ warnings: string[] }> {
  const warnings: string[] = [];

  try {
    const owned = await db.select({ id: agents.id }).from(agents).where(eq(agents.userId, userId));
    for (const agent of owned) {
      try {
        await deleteOwnedAgent(userId, agent.id);
      } catch (err) {
        console.error("Couldn't delete an agent while deleting a user", { name: err instanceof Error ? err.name : typeof err });
        if (!warnings.includes(BROWSER_WARNING)) warnings.push(BROWSER_WARNING);
      }
    }
  } catch (err) {
    console.error("Couldn't list agents while deleting a user", { name: err instanceof Error ? err.name : typeof err });
    warnings.push(BROWSER_WARNING);
  }

  try {
    const [widgetRows, scheduleRows] = await Promise.all([
      db.select({ jobScheduleIds: widgets.jobScheduleIds }).from(widgets).where(eq(widgets.userId, userId)),
      db.select({ jobScheduleIds: agentSchedules.jobScheduleIds }).from(agentSchedules).where(eq(agentSchedules.userId, userId)),
    ]);
    await deleteJobSchedules([...new Set([...widgetRows, ...scheduleRows].flatMap((row) => row.jobScheduleIds))]);
  } catch (err) {
    console.error("Couldn't remove a schedule while deleting a user", { name: err instanceof Error ? err.name : typeof err });
    warnings.push("Couldn't remove a scheduled job.");
  }

  try {
    await disconnectAllApps(userId);
  } catch (err) {
    logAppsFailure("Couldn't remove a user's connected apps", err);
    warnings.push("Couldn't remove their connected apps.");
  }

  await db.delete(users).where(eq(users.id, userId));
  return { warnings };
}

