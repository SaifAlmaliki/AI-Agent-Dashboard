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
 * How long finishTask waits before each retry: 31 s in all, 91 s at the very worst with the 10-s limit of each of the six
 * calls. A run aborts 10 s before its time is up and the sweeper ends the task a minute after that, so a retry lands first
 * unless rca-api is slow all the way through; then the sweeper ends the task with a message and the late report finds the task ended.
 * The run token (valid 120 s past the run) still works for every retry.
 */
export const FINISH_RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 16000];

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/**
 * Reports how the run ended; rca-api records it and adds it to the conversation. Only the first call for a task does
 * anything, so repeating it after a lost answer is safe. A server error or an unreachable rca-api is retried after
 * `FINISH_RETRY_DELAYS_MS`; a refusal (4xx) never is. Never throws: when it still can't be saved, it says so in the log
 * and the sweeper ends the task, with a message, once it is past its time. `sleep` is only for tests.
 */
export async function finishTask(auth: ApiAuth, taskId: string, outcome: TaskOutcome, details: FinishDetails = {}, sleep = wait): Promise<void> {
  const body = {
    ...("result" in outcome ? { result: outcome.result } : { error: outcome.error }),
    usedBrowser: details.usedBrowser ?? false,
    touchedPrivateData: details.touchedPrivateData ?? false,
    actionsTaken: details.actionsTaken ?? [],
  };
  for (let retry = 0; ; retry++) {
    const result = await api(auth, "post", "/v1/tasks/{id}/finish", { params: { id: taskId }, body });
    if (result.ok) return;
    if (result.status < 500 || retry === FINISH_RETRY_DELAYS_MS.length) {
      console.error("Couldn't report how a task ended", { taskId, outcome: "result" in outcome ? "result" : "error", status: result.status, code: result.code });
      return;
    }
    await sleep(FINISH_RETRY_DELAYS_MS[retry]);
  }
}
