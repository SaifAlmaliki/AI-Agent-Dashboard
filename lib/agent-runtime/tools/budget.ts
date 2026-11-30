import type { RunLimits } from "@/lib/agent-runtime/limits";

type BudgetedTool = "web_search" | "read_webpage" | "browser" | "apps";

export type ToolBudget = {
  take: (tool: BudgetedTool) => boolean;
  /** False once the run's working time is up. */
  hasTime: () => boolean;
};

/** Per-run limits on tools that cost money or make outside requests. maxTurns alone wouldn't cap parallel calls. */
export function createToolBudget(limits: RunLimits): ToolBudget {
  const remaining = { web_search: limits.searches, read_webpage: limits.pages, browser: limits.browserSteps, apps: limits.appCalls };
  const deadline = Date.now() + limits.workSeconds * 1000;
  return {
    take(tool) {
      if (remaining[tool] <= 0) return false;
      remaining[tool]--;
      return true;
    },
    hasTime: () => Date.now() < deadline,
  };
}
