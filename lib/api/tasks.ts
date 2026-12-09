// Server-only: the background-task endpoints of rca-api. Import from route handlers and the agent runtime.
import { api, expectOk, userMessage, type ApiAuth } from "./client.ts";
import type { components } from "./types.ts";
import type { ActionTaken } from "../agent-runtime/protocol.ts";

export type AgentTaskSummary = components["schemas"]["TaskSummary"];
export type TaskForRun = components["schemas"]["TaskForRun"];
export type TaskRef = components["schemas"]["TaskRef"];
export type WidgetForRun = components["schemas"]["WidgetForRun"];
export type ScheduleForRun = components["schemas"]["ScheduleForRun"];

export type TaskOutcome = { result: string } | { error: string };
export type FinishDetails = { usedBrowser?: boolean; touchedPrivateData?: boolean; actionsTaken?: ActionTaken[] };

/** The agent's latest background tasks from the chat, newest first. A pure read. Throws an ApiError when rca-api can't answer. */
export const listTasks = async (auth: ApiAuth, agentId: string, limit?: number): Promise<AgentTaskSummary[]> =>
  expectOk(await api(auth, "get", "/v1/agents/{id}/tasks", { params: { id: agentId }, query: { limit } }));

/** Queues a background task for the chat's agent; rca-jobs hands it to the web app to run. A refusal comes back as a message, so the model can tell the user. */
export async function startTask(auth: ApiAuth, agentId: string, title: string, prompt: string): Promise<{ ok: true; id: string } | { ok: false; message: string }> {
  const result = await api(auth, "post", "/v1/agents/{id}/tasks", { params: { id: agentId }, body: { title, prompt } });
  return result.ok ? { ok: true, id: result.data.id } : { ok: false, message: userMessage(result) };
}

/** queued -> running for the run the token was made for. 409 `already_claimed`: another delivery got there first. */
export const claimTask = (auth: ApiAuth, taskId: string) => api(auth, "post", "/v1/tasks/{id}/claim", { params: { id: taskId } });

/**
 * Reports how the run ended; rca-api records it and adds it to the conversation. Only the first call for a task does anything.
 * Never throws: when it can't be saved the sweeper ends the task, with a message, once it is past its time.
 */
export async function finishTask(auth: ApiAuth, taskId: string, outcome: TaskOutcome, details: FinishDetails = {}): Promise<void> {
  const result = await api(auth, "post", "/v1/tasks/{id}/finish", {
    params: { id: taskId },
    body: {
      ...("result" in outcome ? { result: outcome.result } : { error: outcome.error }),
      usedBrowser: details.usedBrowser ?? false,
      touchedPrivateData: details.touchedPrivateData ?? false,
      actionsTaken: details.actionsTaken ?? [],
    },
  });
  if (!result.ok) console.error("Couldn't report how a task ended", { taskId, status: result.status, code: result.code });
}
