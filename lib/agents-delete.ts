import { and, eq } from "drizzle-orm";
import { agentBrowsers, agentSchedules, agents, db, widgets } from "@/db";
import { closeSession, getBrowserbase, isBrowserAvailable } from "@/lib/agent-runtime/browser/lease";
import { deleteJobSchedules } from "@/lib/schedules/sync";

export type CleanupReport = { onJobsFailed?: () => void; onBrowserFailed?: () => void };

/**
 * Deletes one of the user's agents. Chat, widgets, schedules, tasks, approvals and the browser row
 * go with it. Token usage stays, so the usage report still counts those runs.
 * Jobs schedules and the cloud-browser login context are removed after the row, and a failure there
 * is logged: a leftover schedule finds nothing to run, because the agent is already gone.
 * `report` is told about those failures for callers that want to pass them on.
 */
export async function deleteOwnedAgent(userId: string, agentId: string, report?: CleanupReport): Promise<boolean> {
  const [widgetRows, scheduleRows, browser] = await Promise.all([
    db
      .select({ jobScheduleIds: widgets.jobScheduleIds })
      .from(widgets)
      .where(and(eq(widgets.userId, userId), eq(widgets.agentId, agentId))),
    db
      .select({ jobScheduleIds: agentSchedules.jobScheduleIds })
      .from(agentSchedules)
      .where(and(eq(agentSchedules.userId, userId), eq(agentSchedules.agentId, agentId))),
    db.query.agentBrowsers.findFirst({
      where: and(eq(agentBrowsers.userId, userId), eq(agentBrowsers.agentId, agentId)),
      columns: { contextId: true, sessionId: true },
    }),
  ]);

  const [deleted] = await db
    .delete(agents)
    .where(and(eq(agents.id, agentId), eq(agents.userId, userId)))
    .returning({ id: agents.id });
  if (!deleted) return false;

  const jobIds = [...new Set([...widgetRows, ...scheduleRows].flatMap((row) => row.jobScheduleIds))];
  const [jobsFailed, browserForgotten] = await Promise.all([deleteJobSchedules(jobIds), browser ? forgetBrowser(agentId, browser) : Promise.resolve(true)]);
  if (jobsFailed > 0) report?.onJobsFailed?.();
  if (!browserForgotten) report?.onBrowserFailed?.();
  return true;
}

/** Releases a live session, then deletes the login context. Returns false when the context couldn't be deleted. */
async function forgetBrowser(agentId: string, browser: { contextId: string; sessionId: string | null }): Promise<boolean> {
  if (!isBrowserAvailable()) {
    console.error("Cloud browser context left behind: the API key isn't set");
    return false;
  }
  if (browser.sessionId && browser.sessionId !== "starting") {
    await closeSession(agentId, browser.sessionId).catch((err) =>
      console.error("Cloud browser session release failed while deleting an agent", {
        status: (err as { status?: unknown })?.status,
      }),
    );
  }
  const remove = () => getBrowserbase().contexts.delete(browser.contextId);
  try {
    await remove();
    return true;
  } catch {
    // A session can still be closing. One more try, then leave a log.
    await new Promise((resolve) => setTimeout(resolve, 1000));
    return remove().then(
      () => true,
      (err) => {
        console.error("Cloud browser context delete failed", { status: (err as { status?: unknown })?.status });
        return false;
      },
    );
  }
}
