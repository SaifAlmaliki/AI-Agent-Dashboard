import { eq } from "drizzle-orm";
import { agentSchedules, agents, db, users, widgets } from "@/db";
import { deleteOwnedAgent } from "@/lib/agents-delete";
import { disconnectAllApps, logAppsFailure } from "@/lib/apps/composio";
import { revokeUserSessions } from "@/lib/auth/sessions";
import { deleteJobSchedules } from "@/lib/schedules/sync";

const BROWSER_WARNING = "Couldn't remove a cloud browser login.";
const JOBS_WARNING = "Couldn't remove a scheduled job.";
const AGENT_WARNING = "Couldn't fully remove one of their agents.";
const APPS_WARNING = "Couldn't remove their connected apps.";

const errorName = (err: unknown) => (err instanceof Error ? err.name : typeof err);

/**
 * Deletes a user and everything that belongs to them. Outside cleanup (cloud browser logins, Jobs schedules,
 * connected apps) is best effort: a failure is logged and returned as a warning, and the account is deleted regardless.
 */
export async function deleteUser(userId: string): Promise<{ warnings: string[] }> {
  const warnings = new Set<string>();

  // Stop the account first so it can't create new outside resources during the slow cleanup below.
  const now = new Date();
  await db.update(users).set({ disabledAt: now, updatedAt: now }).where(eq(users.id, userId));
  await revokeUserSessions(userId);

  try {
    const owned = await db.select({ id: agents.id }).from(agents).where(eq(agents.userId, userId));
    for (const agent of owned) {
      try {
        await deleteOwnedAgent(userId, agent.id, {
          onJobsFailed: () => warnings.add(JOBS_WARNING),
          onBrowserFailed: () => warnings.add(BROWSER_WARNING),
        });
      } catch (err) {
        console.error("Couldn't delete an agent while deleting a user", { name: errorName(err) });
        warnings.add(AGENT_WARNING);
      }
    }
  } catch (err) {
    console.error("Couldn't list agents while deleting a user", { name: errorName(err) });
    warnings.add(AGENT_WARNING);
  }

  try {
    const [widgetRows, scheduleRows] = await Promise.all([
      db.select({ jobScheduleIds: widgets.jobScheduleIds }).from(widgets).where(eq(widgets.userId, userId)),
      db.select({ jobScheduleIds: agentSchedules.jobScheduleIds }).from(agentSchedules).where(eq(agentSchedules.userId, userId)),
    ]);
    const failed = await deleteJobSchedules([...new Set([...widgetRows, ...scheduleRows].flatMap((row) => row.jobScheduleIds))]);
    if (failed > 0) warnings.add(JOBS_WARNING);
  } catch (err) {
    console.error("Couldn't remove a schedule while deleting a user", { name: errorName(err) });
    warnings.add(JOBS_WARNING);
  }

  try {
    await disconnectAllApps(userId);
  } catch (err) {
    logAppsFailure("Couldn't remove a user's connected apps", err);
    warnings.add(APPS_WARNING);
  }

  await db.delete(users).where(eq(users.id, userId));
  return { warnings: [...warnings] };
}
