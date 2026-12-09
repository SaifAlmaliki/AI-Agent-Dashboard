import { tool } from "@openai/agents";
import { z } from "zod";
import { startAgentTask, type TaskOwner } from "@/lib/agent-tasks";
import type { AgentRunEvent } from "@/lib/agent-runtime/protocol";
import type { ApiAuth } from "@/lib/api/client";

export function createBackgroundTaskTool(auth: ApiAuth, owner: TaskOwner, emit: (event: AgentRunEvent) => void) {
  return tool({
    name: "start_background_task",
    description:
      "Hand long work to a background run that keeps going after this chat ends, then tell the user it started and end your reply. Use it when a job would take more than a few minutes or dozens of steps, such as crawling many pages or filling many forms. It starts with no memory of this chat and can't ask questions, so the brief must include every detail. The user sees the result here when it finishes.",
    parameters: z.object({
      title: z.string().describe("A few words the user will recognize."),
      brief: z.string().describe("The whole task: goal, sites, data to use, what to return, and anything they already confirmed."),
    }),
    execute: async ({ title, brief }) => {
      const started = await startAgentTask(auth, owner, title.slice(0, 120), brief.slice(0, 20_000));
      if (!started.ok) return `The background task didn't start: ${started.message} Do what you can here instead, or tell the user.`;
      emit({ type: "task_started", taskId: started.id, title: title.slice(0, 120) });
      return "The background task has started. Tell the user, and end your reply. Don't claim any results yet.";
    },
  });
}
