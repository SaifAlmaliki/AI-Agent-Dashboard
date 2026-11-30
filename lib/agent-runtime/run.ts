import { randomUUID } from "node:crypto";
import { Agent, assistant, run, setTracingDisabled, user, type Usage } from "@openai/agents";
import { getSavedLoginHosts, isBrowserAvailable } from "@/lib/agent-runtime/browser/lease";
import { buildAgentInstructions } from "@/lib/agent-runtime/instructions";
import { getRunLimits, type RunMode } from "@/lib/agent-runtime/limits";
import { resolveAgentModel } from "@/lib/agent-runtime/model";
import type { AgentChatMessage, AgentRunEvent } from "@/lib/agent-runtime/protocol";
import { createAgentToolset, describeToolCall } from "@/lib/agent-runtime/tools";
import { createWorkLog } from "@/lib/agent-runtime/work-log";
import { saveWidgetDataFromRun, writeWrapUp } from "@/lib/agent-runtime/wrap-up";
import { hasPermissions, type SchedulePermissions } from "@/lib/schedules/permissions";
import { describeRule } from "@/lib/schedules/rule";
import { listActiveSchedules } from "@/lib/schedules/store";
import { fittingForms, resolveWidgetForm, type WidgetRecord } from "@/lib/widgets/spec";
import { createUsageMeter, type UsageSource } from "@/lib/usage/meter";
import { recordUsage } from "@/lib/usage/store";
import { tokenLimitError } from "@/lib/plan-limits";
import { AgentRunError } from "@/lib/agent-runtime/errors";
import { listWidgets } from "@/lib/widgets/store";

// Traces hold conversation text, which shouldn't be stored with OpenAI.
setTracingDisabled(true);

export type RunnableAgent = {
  id: string;
  userId: string;
  name: string;
  instructions: string | null;
};

export type AgentRunOptions = {
  mode: RunMode;
  useBrowser: boolean;
  /** The conversation already holds private data read by an earlier reply. */
  priorPrivateData?: boolean;
  /** The user's IANA timezone. */
  timezone?: string;
  /** Set when this run is a widget's update. */
  widgetUpdate?: { widgetId: string; startOnPrivateData: boolean };
  /** The task itself may hold private data, so the run starts with tools that reach other sites off. */
  startOnPrivateData?: boolean;
  /** What a scheduled run may send or change without asking, as the user confirmed it. */
  permissions?: SchedulePermissions;
  /** What started the run, for the usage records. Defaults to "chat" in chat mode and "task" otherwise. */
  source?: UsageSource;
};

function toInput({ role, content, attachments }: AgentChatMessage) {
  if (role === "agent") return assistant(content);
  // Only file names reach the server so far, so tell the model rather than let it pretend to have read them.
  const note = attachments?.length
    ? `[The user attached: ${attachments.join(", ")}. You can't see the contents of these files yet. Tell them if you need the contents.]`
    : "";
  return user([content, note].filter(Boolean).join("\n\n"));
}

/** What the agent needs to change a widget. It says which forms its data can fill but not the values, because some can be private. */
function describeWidget({ id, title, subtitle, schedule, scheduleEnabled, design, data }: WidgetRecord) {
  const { name, style, theme, icon, illustration, logo, pattern } = design;
  return { id, title, subtitle, updates: schedule ? `${describeRule(schedule)}${scheduleEnabled ? "" : " (paused)"}` : null, look: { name, form: resolveWidgetForm(design, data), style: style ?? "classic", theme, icon, illustration: illustration ?? null, app_logo: logo, pattern }, formsItsDataFits: fittingForms(data, { illustration: !!illustration }) };
}

/**
 * Yields the agent's reply as it happens: text deltas, tool calls and tool events. Throws if the run fails.
 * The browser session opens on the agent's first browser step, and it's closed here on every way out:
 * finished, failed, or the user left.
 */
export async function* streamAgentReply(
  agent: RunnableAgent,
  messages: AgentChatMessage[],
  signal: AbortSignal,
  options: AgentRunOptions = { mode: "chat", useBrowser: true },
): AsyncGenerator<AgentRunEvent> {
  // Refused before anything is opened or spent. AgentRunError's message reaches the chat, task or widget as is.
  const overLimit = await tokenLimitError(agent.userId);
  if (overLimit) throw new AgentRunError(overLimit);

  const { model, modelSettings, name: modelName } = await resolveAgentModel();
  // Every model call in the run is counted and saved as the run ends, however it ends.
  const usage = createUsageMeter();
  const agentUsage = { kind: "agent", model: modelName } as const;
  const runRecord = { runId: randomUUID(), userId: agent.userId, agentId: agent.id, source: options.source ?? (options.mode === "chat" ? "chat" : "task") } as const;
  const savedLoginHosts = options.useBrowser && isBrowserAvailable() ? await getSavedLoginHosts(agent.id) : [];
  const widgets = options.mode === "chat" ? await listWidgets(agent.userId, { agentId: agent.id }) : [];
  const schedules = options.mode === "chat" ? await listActiveSchedules(agent.userId, agent.id) : [];
  const toolset = createAgentToolset(
    { userId: agent.userId, agentId: agent.id },
    {
      ...options,
      usage,
      savedLoginHosts,
      // Scheduled runs on one agent can come due together, and they all want its one browser.
      browserWaitSeconds: options.mode === "background" ? Math.floor(getRunLimits("background").workSeconds / 2) : 0,
      userText: messages
        .filter((message) => message.role === "user")
        .map((message) => message.content)
        .join("\n"),
    },
  );

  let widgetSaved = false;
  // Read in `finally`, so a failed or stopped run still records what it used.
  let runUsage: (() => Usage) | undefined;
  function* drainToolEvents(): Generator<AgentRunEvent> {
    for (const event of toolset.drainEvents()) {
      if (event.type === "widget_updated") widgetSaved = true;
      yield event;
    }
  }

  try {
    const instructions = buildAgentInstructions({
      name: agent.name,
      instructions: agent.instructions,
      toolNames: toolset.tools.map((tool) => tool.name),
      savedLoginHosts,
      mode: options.mode,
      timezone: options.timezone,
      widgets: widgets.map(describeWidget),
      schedules: schedules.map(({ id, title, rule, timezone, enabled, permissions }) => ({ id, title, when: describeRule(rule), timezone, paused: !enabled, ...(hasPermissions(permissions) && { actsWithoutAsking: permissions }) })),
    });
    const sdkAgent = new Agent({ name: agent.name, instructions, model, modelSettings, tools: toolset.tools });

    // Running out of turns shouldn't lose the work, so one last model call with no tools writes up what it found.
    let wrapUp: string | undefined;
    const result = await run(sdkAgent, messages.map(toInput), {
      stream: true,
      signal,
      maxTurns: getRunLimits(options.mode).maxTurns,
      errorHandlers: {
        maxTurns: async ({ runData }) => {
          wrapUp = await writeWrapUp({
            name: agent.name,
            instructions,
            model,
            modelSettings,
            history: runData.history,
            signal,
            onUsage: (used) => usage.addRun(used, agentUsage),
          });
          return { finalOutput: wrapUp };
        },
      },
    });

    runUsage = () => result.state.usage;

    const workLog = createWorkLog(toolset.hasPrivateData);
    for await (const event of result) {
      if (event.type === "raw_model_stream_event" && event.data.type === "output_text_delta") {
        yield { type: "text", delta: event.data.delta };
      } else if (
        event.type === "run_item_stream_event" &&
        event.name === "tool_called" &&
        event.item.type === "tool_call_item" &&
        event.item.rawItem.type === "function_call"
      ) {
        const { name, arguments: args, callId } = event.item.rawItem;
        workLog.noteCall(callId, name, args);
        yield { type: "tool", label: describeToolCall(name, args) };
      } else if (
        event.type === "run_item_stream_event" &&
        event.name === "tool_output" &&
        event.item.type === "tool_call_output_item" &&
        event.item.rawItem.type === "function_call_result"
      ) {
        workLog.noteOutput(event.item.rawItem.callId, event.item.output);
      }
      yield* drainToolEvents();
    }
    await result.completed;
    if (result.error) throw result.error;

    yield* drainToolEvents();

    const saveTool = options.widgetUpdate && !widgetSaved && toolset.tools.find((tool) => tool.name === "update_widget_data");
    if (saveTool) {
      console.warn("A widget update ended without saving, so it gets one more turn to save what it found");
      // Falls back to what the caller already does for a run that saved nothing, so a failure here isn't a failed run.
      await saveWidgetDataFromRun({ saveTool, model, modelSettings, history: result.history, signal, onUsage: (used) => usage.addRun(used, agentUsage) }).catch((err) => console.error("Couldn't save a widget update's data", err instanceof Error ? err.name : "unknown error"));
      yield* drainToolEvents();
    }

    if (wrapUp) yield { type: "text", delta: wrapUp };

    const work = options.mode === "chat" ? workLog.text() : undefined;
    if (work) yield { type: "work_log", text: work };
    if (toolset.hasPrivateData()) yield { type: "private_data" };
  } finally {
    usage.addRun(runUsage?.(), agentUsage);
    // Closing the browser reports its model's tokens, so this comes before saving.
    await toolset.close();
    await recordUsage(runRecord, usage.entries());
  }
}
