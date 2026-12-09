import { and, count, desc, eq, inArray } from "drizzle-orm";
import { agentTasks, db } from "@/db";
import { getJobTimeoutSeconds } from "@/lib/agent-runtime/limits";
import type { ActionTaken } from "@/lib/agent-runtime/protocol";
import type { ApiAuth } from "@/lib/api/client";
import { saveTaskMessage } from "@/lib/api/conversation";
import { getJobRun, startJobRun } from "@/lib/jobs";

export type TaskOwner = { agentId: string; userId: string };

/** What the browser sees. Leaves out the prompt, which it doesn't need. */
export type AgentTaskSummary = {
  id: string;
  title: string;
  status: string;
  result: string | null;
  error: string | null;
  createdAt: string;
};

const ACTIVE = ["queued", "running"];
/** Each active task holds a job slot and blocks the agent's one browser, so keep them few. */
const MAX_ACTIVE_TASKS = 3;

/** Creates the task and asks Jobs to run it. Failures come back as a message, so the model can tell the user. */
export async function startAgentTask(
  auth: ApiAuth,
  { agentId, userId }: TaskOwner,
  title: string,
  prompt: string,
): Promise<{ ok: true; id: string } | { ok: false; message: string }> {
  const [{ value: active }] = await db
    .select({ value: count() })
    .from(agentTasks)
    .where(and(eq(agentTasks.agentId, agentId), eq(agentTasks.source, "chat"), inArray(agentTasks.status, ACTIVE)));
  if (active >= MAX_ACTIVE_TASKS) return { ok: false, message: "This agent already has the most background tasks it can run at once." };

  const [task] = await db.insert(agentTasks).values({ agentId, userId, title, prompt }).returning({ id: agentTasks.id });
  try {
    const run = await startJobRun({
      path: "/api/jobs/agent-tasks",
      body: { taskId: task.id },
      timeoutSeconds: getJobTimeoutSeconds(),
    });
    await db.update(agentTasks).set({ jobRunId: run.id }).where(eq(agentTasks.id, task.id));
    return { ok: true, id: task.id };
  } catch (err) {
    const status = (err as { status?: unknown })?.status;
    console.error("Background task failed to start", { status });
    const message = status === 429 ? "Too many background tasks are running right now." : "The background service couldn't be reached.";
    await finishTask(auth, task.id, { error: message });
    return { ok: false, message };
  }
}

/** Marks a queued task as running. A run can be delivered twice, and only the first delivery gets it. */
export async function claimTask(id: string) {
  const [task] = await db
    .update(agentTasks)
    .set({ status: "running" })
    .where(and(eq(agentTasks.id, id), eq(agentTasks.status, "queued")))
    .returning();
  return task;
}

/** Records the outcome and adds it to the conversation. Only the first call for a task does anything. */
export async function finishTask(auth: ApiAuth, id: string, outcome: { result: string } | { error: string }, details: { usedBrowser?: boolean; touchedPrivateData?: boolean; actionsTaken?: ActionTaken[] } = {}) {
  const [task] = await db
    .update(agentTasks)
    .set({
      status: "result" in outcome ? "succeeded" : "failed",
      result: "result" in outcome ? outcome.result : null,
      error: "error" in outcome ? outcome.error : null,
      finishedAt: new Date(),
      usedBrowser: details.usedBrowser ?? false,
      actionsTaken: details.actionsTaken ?? [],
    })
    .where(and(eq(agentTasks.id, id), inArray(agentTasks.status, ACTIVE)))
    .returning();
  // A widget's updates land on the widget. Repeating them in the chat would bury the conversation.
  if (task?.source === "widget") return;
  // The result is safe on the task row, so a failure here shouldn't turn a finished task into a failed one.
  if (task) await saveTaskMessage(auth, task, details.touchedPrivateData ?? false).catch((err) => console.error("Couldn't add a task result to the chat", err));
}

/** Whether this delivery from Jobs has already started a run. */
export async function wasRunHandled(jobRunId: string): Promise<boolean> {
  const [row] = await db.select({ id: agentTasks.id }).from(agentTasks).where(eq(agentTasks.jobRunId, jobRunId)).limit(1);
  return !!row;
}

/** If the job gave up (a timeout, or our route crashed) nothing else will finish the task, so do it here. */
async function settleDeadTask(auth: ApiAuth, task: { id: string; jobRunId: string | null }): Promise<boolean> {
  if (!task.jobRunId) return false;
  const run = await getJobRun(task.jobRunId).catch(() => undefined);
  if (run?.status !== "failed" && run?.status !== "cancelled") return false;
  await finishTask(auth, task.id, { error: "The task ran out of time or stopped before it finished." });
  return true;
}

/** The agent's latest tasks, newest first. */
export async function getAgentTasks(auth: ApiAuth, userId: string, agentId: string, limit = 10): Promise<AgentTaskSummary[]> {
  const query = () =>
    db.query.agentTasks.findMany({
      where: and(eq(agentTasks.agentId, agentId), eq(agentTasks.userId, userId), eq(agentTasks.source, "chat")),
      orderBy: desc(agentTasks.createdAt),
      limit,
    });

  let rows = await query();
  const settled = await Promise.all(rows.filter((row) => ACTIVE.includes(row.status)).map((row) => settleDeadTask(auth, row)));
  if (settled.some(Boolean)) rows = await query();

  return rows.map(({ id, title, status, result, error, createdAt }) => ({
    id,
    title,
    status,
    result,
    error,
    createdAt: createdAt.toISOString(),
  }));
}
