import { describeRunError } from "@/lib/agent-runtime/errors";
import { getJobTimeoutSeconds } from "@/lib/agent-runtime/limits";
import { streamAgentReply } from "@/lib/agent-runtime/run";
import type { ApiAuth } from "@/lib/api/client";
import { finishTask, type TaskForRun } from "@/lib/api/tasks";

/** Runs a task the agent started from the chat and reports what it wrote last. `auth` is the run's token. */
export async function runChatTask(auth: ApiAuth, { task, agent }: TaskForRun): Promise<void> {
  try {
    // Just under the job's own limit, so the failure gets recorded here rather than the sweeper ending the task
    const signal = AbortSignal.timeout((getJobTimeoutSeconds() - 10) * 1000);
    const reply = streamAgentReply(agent, [{ role: "user", content: task.prompt }], signal, { mode: "background", useBrowser: true, source: "task", auth });

    // Text before a tool call is commentary, so the result is what the agent wrote last.
    let result = "";
    for await (const event of reply) {
      if (event.type === "tool") result = "";
      else if (event.type === "text") result += event.delta;
    }

    if (result.trim()) await finishTask(auth, task.id, { result });
    else await finishTask(auth, task.id, { error: "The agent finished without writing a result." });
  } catch (err) {
    await finishTask(auth, task.id, { error: describeRunError(err, task.agentId) });
  }
}
