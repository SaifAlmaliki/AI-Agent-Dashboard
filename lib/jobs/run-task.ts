import type { ApiAuth } from "@/lib/api/client";
import { finishTask, type TaskForRun } from "@/lib/api/tasks";
import { runChatTask } from "@/lib/jobs/run-chat-task";
import { runScheduledTask } from "@/lib/schedules/service";
import { runWidgetUpdate } from "@/lib/widgets/run-update";

/**
 * Runs a claimed task to the end, whatever started it. `auth` is the run token, so every call to rca-api in the run
 * is scoped to this one task. Every path ends in `finishTask`; nothing here throws.
 */
export async function runClaimedTask(auth: ApiAuth, claim: TaskForRun): Promise<void> {
  const { task, agent, widget, schedule } = claim;
  if (task.source === "widget") {
    if (!widget) return finishTask(auth, task.id, { error: "This widget no longer exists." });
    return runWidgetUpdate(auth, task, widget, agent);
  }
  if (task.source === "schedule") {
    if (!schedule) return finishTask(auth, task.id, { error: "This schedule no longer exists." });
    return runScheduledTask(auth, task, schedule, agent);
  }
  return runChatTask(auth, claim);
}
