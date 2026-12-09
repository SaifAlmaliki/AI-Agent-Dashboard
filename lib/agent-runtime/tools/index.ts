import type { Tool } from "@openai/agents";
import { hostsMentionedIn } from "@/lib/agent-runtime/browser/hosts";
import { isBrowserAvailable } from "@/lib/agent-runtime/browser/lease";
import { createBrowserGuard, createBrowserRun, type BrowserGuard } from "@/lib/agent-runtime/browser/run";
import { getRunLimits, type RunMode } from "@/lib/agent-runtime/limits";
import type { AgentRunEvent } from "@/lib/agent-runtime/protocol";
import { createAppsMcp } from "@/lib/agent-runtime/apps/mcp";
import { createAppTools } from "@/lib/agent-runtime/tools/apps";
import { createBackgroundTaskTool } from "@/lib/agent-runtime/tools/background-task";
import { createBrowserTools } from "@/lib/agent-runtime/tools/browser";
import { createToolBudget } from "@/lib/agent-runtime/tools/budget";
import { calculatorTool } from "@/lib/agent-runtime/tools/calculator";
import { currentTimeTool } from "@/lib/agent-runtime/tools/current-time";
import { createReadWebpageTool } from "@/lib/agent-runtime/tools/read-webpage";
import { createShowResultTool } from "@/lib/agent-runtime/tools/show-result";
import { createScheduleTool } from "@/lib/agent-runtime/tools/schedules";
import { createWebSearchTool, isWebSearchAvailable } from "@/lib/agent-runtime/tools/web-search";
import { createWidgetTools, createWidgetUpdateTool } from "@/lib/agent-runtime/tools/widgets";
import type { ApiAuth } from "@/lib/api/client";
import { actionLabel, appForAction, findApp } from "@/lib/apps/catalog";
import { areAppsAvailable } from "@/lib/apps/composio";
import { areJobsAvailable } from "@/lib/jobs";
import type { SchedulePermissions } from "@/lib/schedules/permissions";
import type { UsageMeter } from "@/lib/usage/meter";

/** Who a run is for, and what its tools call rca-api with: the session of the request that started the run. */
export type AgentToolContext = { userId: string; agentId: string; auth: ApiAuth };

export type AgentToolOptions = {
  mode: RunMode;
  useBrowser: boolean;
  /** What the user wrote. Sites named here stay reachable after the run has used a signed-in site. */
  userText?: string;
  /** Sites with a saved login in this agent's browser. */
  savedLoginHosts?: string[];
  /** The conversation already holds private data read by an earlier reply. */
  priorPrivateData?: boolean;
  /** The user's IANA timezone, for scheduling. */
  timezone?: string;
  /** Set when this run is a widget's update. */
  widgetUpdate?: { widgetId: string; startOnPrivateData: boolean };
  /** The task itself may hold private data, so the run starts with tools that reach other sites off. */
  startOnPrivateData?: boolean;
  /** What a scheduled run may send or change without asking, as the user confirmed it. */
  permissions?: SchedulePermissions;
  /** How long a background run waits for the agent's browser if another run has it. */
  browserWaitSeconds?: number;
  /** Counts tokens that tools spend on their own model calls (web search, the browser's model). */
  usage?: UsageMeter;
};

export type AgentToolset = {
  tools: Tool[];
  /** Events from tools since the last call. */
  drainEvents: () => AgentRunEvent[];
  /** True once this run has read a signed-in site or a connected app. */
  hasPrivateData: () => boolean;
  /** Ends anything the run opened: the browser session and the connection to Composio. */
  close: () => Promise<void>;
};

/** How each tool appears to people. `detailArg` is the argument shown next to the name in the chat. */
const TOOL_INFO: Record<string, { label: string; detailArg?: string }> = {
  web_search: { label: "Web search", detailArg: "query" },
  read_webpage: { label: "Read webpage", detailArg: "url" },
  calculator: { label: "Calculator", detailArg: "expression" },
  current_time: { label: "Current time", detailArg: "timezone" },
  browser_open: { label: "Cloud browser", detailArg: "url" },
  browser_act: { label: "Browser", detailArg: "instruction" },
  browser_read_page: { label: "Browser: reading the page" },
  browser_scroll: { label: "Browser: scrolling", detailArg: "direction" },
  browser_extract: { label: "Browser: finding", detailArg: "instruction" },
  browser_find_actions: { label: "Browser: looking for", detailArg: "instruction" },
  browser_request_login: { label: "Asked you to sign in", detailArg: "url" },
  start_background_task: { label: "Background task", detailArg: "title" },
  check_app_connection: { label: "Connected apps", detailArg: "app" },
  app_find_actions: { label: "Looking through", detailArg: "app" },
  app_run_action: { label: "App action" },
  show_result: { label: "Preparing the results" },
  offer_widget: { label: "Suggesting a widget", detailArg: "title" },
  propose_widget_designs: { label: "Designing your widget", detailArg: "title" },
  update_widget_data: { label: "Updating a widget" },
  propose_widget_edit: { label: "Editing your widget" },
  propose_schedule: { label: "Preparing a schedule", detailArg: "title" },
};

/** Whether a step's label from describeToolCall means the run used the cloud browser. */
export const isBrowserStep = (label: string) => label.startsWith("Cloud browser") || label.startsWith("Browser");

/** Hides a tool from the model once the run has seen a signed-in site, so private data can't leave through it. */
function offOnPrivateData<T extends Tool>(tool: T, guard: BrowserGuard): T {
  return { ...tool, isEnabled: async () => !guard.onPrivateData };
}

/**
 * The tools an agent gets for one run, created per run so their limits apply per run. Add integrations
 * here, scoped to the context's user and agent, so every model picks them up.
 *
 * Stick to function tools.
 *
 * Any tool that reads private data must go through the guard as the browser does, and any tool that
 * reaches other sites must use offOnPrivateData. Together they keep page text from getting the model
 * to carry private data elsewhere.
 */
export function createAgentToolset(context: AgentToolContext, options: AgentToolOptions): AgentToolset {
  const limits = getRunLimits(options.mode);
  const budget = createToolBudget(limits);

  // A background brief is written by the model, so naming a site in one doesn't count as the user choosing it.
  const guard = createBrowserGuard(options.mode === "chat" ? hostsMentionedIn(options.userText ?? "") : []);
  const browser = createBrowserRun({
    auth: context.auth,
    owner: context,
    usage: options.usage,
    sessionSeconds: limits.browserSessionSeconds,
    guard,
    waitSeconds: options.browserWaitSeconds,
  });

  // The brief itself may hold private data, so an update like that never gets tools that reach other sites.
  if (options.widgetUpdate?.startOnPrivateData || options.startOnPrivateData) guard.notePrivateData();

  let events: AgentRunEvent[] = [];
  const emit = (event: AgentRunEvent) => events.push(event);

  // Opens nothing yet, so a run that never touches an app pays nothing for it.
  const appsMcp = createAppsMcp(context.userId);

  const tools: Tool[] = [
    ...(isWebSearchAvailable() ? [offOnPrivateData(createWebSearchTool(budget, options.usage), guard)] : []),
    offOnPrivateData(createReadWebpageTool(budget), guard),
    calculatorTool,
    currentTimeTool,
  ];
  if (options.useBrowser && isBrowserAvailable()) {
    tools.push(...createBrowserTools({ browser, guard, budget, savedLoginHosts: options.savedLoginHosts ?? [], emit }));
  }
  if (options.mode === "chat" && areJobsAvailable()) tools.push(offOnPrivateData(createBackgroundTaskTool(context.auth, context, emit), guard));
  if (areAppsAvailable()) {
    tools.push(...createAppTools({ mcp: appsMcp, owner: context, mode: options.mode, guard, budget, emit, scheduledActions: options.mode === "background" ? options.permissions?.actions : [] }));
    if (options.mode === "chat") tools.push(createShowResultTool(emit));
  }
  // None of these reach another site, so they stay on after private data has been read.
  if (options.mode === "chat") {
    tools.push(...createWidgetTools({ owner: context, guard, priorPrivateData: options.priorPrivateData ?? false, timezone: options.timezone ?? "UTC", emit }));
    tools.push(createScheduleTool({ owner: context, guard, priorPrivateData: options.priorPrivateData ?? false, timezone: options.timezone ?? "UTC", emit }));
  }
  if (options.widgetUpdate) tools.push(createWidgetUpdateTool({ widgetId: options.widgetUpdate.widgetId, guard, emit }));

  return {
    tools,
    drainEvents() {
      const drained = events;
      events = [];
      return drained;
    },
    hasPrivateData: () => guard.onPrivateData,
    async close() {
      await Promise.allSettled([browser.close(), appsMcp.close()]);
    },
  };
}

/** A short line for the chat, such as `Web search: best laptops`. Arguments come from the model, so they're only displayed. */
export function describeToolCall(name: string, rawArguments: string): string {
  const info = TOOL_INFO[name];
  if (!info) return name;
  let parsed: Record<string, unknown> | undefined;
  try {
    parsed = JSON.parse(rawArguments);
  } catch {
    // Show the name alone if the arguments aren't valid JSON.
  }
  if (name === "app_run_action" && typeof parsed?.action === "string") {
    const app = appForAction(parsed.action);
    return app ? `${app.name}: ${actionLabel(parsed.action)}` : info.label;
  }
  if (name === "check_app_connection" && typeof parsed?.app === "string") {
    return `Checking your ${(findApp(parsed.app)?.name ?? parsed.app).slice(0, 60)} connection`;
  }
  const detail = info.detailArg ? parsed?.[info.detailArg] : undefined;
  return typeof detail === "string" && detail ? `${info.label}: ${detail.slice(0, 120)}` : info.label;
}
