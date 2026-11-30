"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, CircleX, LoaderCircle } from "lucide-react";
import { formatDistanceToNow } from "date-fns";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { AgentTaskSummary } from "@/lib/agent-tasks";
import { cn } from "@/lib/utils";

const POLL_MS = 5_000;

export const isTaskActive = (task: AgentTaskSummary) => task.status === "queued" || task.status === "running";

export async function fetchAgentTasks(agentId: string): Promise<AgentTaskSummary[] | undefined> {
  const response = await fetch(`/api/agents/${agentId}/tasks`, { cache: "no-store" }).catch(() => undefined);
  if (!response?.ok) return undefined;
  const body: { tasks: AgentTaskSummary[] } = await response.json();
  return body.tasks;
}

/** The agent's recent tasks at a glance. Finished ones also join the conversation. */
export function BackgroundTasks({ agentId }: { agentId: string }) {
  const [tasks, setTasks] = useState<AgentTaskSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>();
  const selected = tasks.find((task) => task.id === selectedId);

  useEffect(() => {
    const refresh = async () => {
      const latest = await fetchAgentTasks(agentId);
      if (latest) setTasks(latest);
    };
    void refresh();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [agentId]);

  if (tasks.length === 0) {
    return <p className="text-sm text-muted-foreground">Long jobs the agent runs in the background appear here.</p>;
  }

  return (
    <>
      <ul className="flex flex-col divide-y">
        {tasks.map((task) => (
          <li key={task.id}>
            <button
              type="button"
              onClick={() => setSelectedId(task.id)}
              className="flex w-full items-center gap-2.5 py-2.5 text-left outline-none hover:text-primary focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <TaskIcon status={task.status} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{task.title}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {formatDistanceToNow(new Date(task.createdAt), { addSuffix: true })}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>

      <Dialog open={!!selected} onOpenChange={(open) => !open && setSelectedId(undefined)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{selected?.title}</DialogTitle>
            <DialogDescription>{selected && isTaskActive(selected) ? "Still working on this." : "Result"}</DialogDescription>
          </DialogHeader>
          <div className={cn("max-h-[60svh] overflow-y-auto text-sm whitespace-pre-wrap", selected?.error && "text-destructive")}>
            {selected?.error ?? selected?.result}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

function TaskIcon({ status }: { status: string }) {
  if (status === "succeeded") return <CheckCircle2 role="img" aria-label="Finished" className="size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />;
  if (status === "failed") return <CircleX role="img" aria-label="Failed" className="size-4 shrink-0 text-destructive" />;
  return <LoaderCircle role="img" aria-label="Running" className="size-4 shrink-0 animate-spin text-primary" />;
}
