import { tool } from "@openai/agents";
import { z } from "zod";
import type { BrowserGuard } from "@/lib/agent-runtime/browser/run";
import type { AgentRunEvent } from "@/lib/agent-runtime/protocol";
import { modelScheduleSchema, ruleFromModel } from "@/lib/schedules/model-input";
import { isReadOnlyAction } from "@/lib/agent-runtime/apps/action-policy";
import { appForAction } from "@/lib/apps/catalog";
import { getAppConnection } from "@/lib/apps/composio";
import { cleanFixedArguments, type ScheduleAction } from "@/lib/schedules/permissions";
import { userMessage, type ApiAuth, type ApiFailure } from "@/lib/api/client";
import { getSchedule, proposeSchedule } from "@/lib/api/schedules";
import { getWidget } from "@/lib/api/widgets";
import { ruleProblem, type ScheduleProposal } from "@/lib/schedules/rule";

type Owner = { userId: string; agentId: string; auth: ApiAuth };

const failure = (code: string, message: string, next: string) => JSON.stringify({ ok: false, code, message, next });

function proposalRefused(refused: ApiFailure): string {
  if (refused.code === "limit_reached") return failure("too_many", "This agent has the most scheduled tasks it can have.", "Tell the user to delete one first.");
  if (refused.code === "bad_schedule") return failure("bad_schedule", refused.detail, "Pick another time, or ask the user which they meant.");
  return failure("not_saved", userMessage(refused), "Tell the user it couldn't be saved right now, and offer to try again.");
}

/** Shows the user a form for a schedule. Nothing runs from this: only their Confirm on the card creates or changes anything. */
export function createScheduleTool({ owner, guard, priorPrivateData, timezone, emit }: { owner: Owner; guard: BrowserGuard; priorPrivateData: boolean; timezone: string; emit: (event: AgentRunEvent) => void }) {
  return tool({
    name: "propose_schedule",
    description:
      "Show the user a form to confirm a scheduled task, or a new update schedule for a widget, with the date, time, frequency and timezone filled in. They can change any of it. Nothing is created or changed until they press Confirm on the card, and you can't confirm for them.",
    parameters: z.object({
      title: z.string().describe("A few words the user will recognize, such as: Morning AI news summary."),
      brief: z.string().describe("Everything each run needs, with no memory of this chat: goal, sites or apps, what to report. Scheduled runs can only look things up and report back. Empty when for_widget_id is set."),
      schedule: modelScheduleSchema,
      use_browser: z.boolean().describe("True if a run needs the cloud browser: a login, clicking, or a page plain reading can't get. False if your other tools can do it."),
      for_widget_id: z.string().nullable().describe("Set to change when this widget updates, instead of creating a task."),
      allowed_actions: z
        .array(
          z.object({
            action: z.string().describe("The exact name from app_find_actions, such as SLACK_SEND_MESSAGE."),
            fixed_arguments: z.array(z.object({ name: z.string().describe("The argument's exact name, such as channel."), value: z.string().describe("Its value, or empty if the user didn't say.") })).describe("Only where it goes: the channel, recipient and so on. Each run always uses these values. Never list the message, subject or other content here, because the run writes that."),
          }),
        )
        .describe("App actions the user asked each run to do without asking, such as sending a message. They confirm these on the form. Empty if the task only reports back."),
      browser_action: z.string().nullable().describe("If the user asked each run to submit something on a website: one sentence naming the site and the action. Otherwise null."),
      refresh_widget_id: z.string().nullable().describe("A widget to refresh after each run, if this task's results belong on it."),
      replaces_schedule_id: z.string().nullable().describe("Set to change a scheduled task you already have: the new one replaces it when they confirm."),
    }),
    execute: async ({ title, brief, schedule, use_browser, allowed_actions, browser_action, for_widget_id, refresh_widget_id, replaces_schedule_id }) => {
      const rule = ruleFromModel(schedule);
      if (!rule) return failure("bad_schedule", "Those schedule details don't make a valid schedule.", "Check the fields for this frequency and call again.");
      // The id doesn't matter here, since this only checks dates. Minutes get spread when it's created.
      const problem = ruleProblem(rule, timezone, "");
      if (problem) return failure("bad_schedule", problem, "Pick another time, or ask the user which they meant.");

      const ownWidget = async (id: string) => {
        const widget = await getWidget(owner.auth, id);
        return widget?.status === "active" && widget.agentId === owner.agentId ? widget : undefined;
      };

      let proposal: ScheduleProposal;
      if (for_widget_id) {
        const widget = await ownWidget(for_widget_id);
        if (!widget) return failure("not_found", "That widget doesn't exist.", "Use an id from your list of widgets.");
        if (!widget.refreshBrief) return failure("snapshot", "This widget has no update task to schedule.", "Use propose_widget_edit with a refresh to give it one.");
        if (rule.kind === "once") return failure("bad_schedule", "A widget's updates need to repeat.", "Pick a repeating frequency.");
        proposal = { id: widget.id, target: "widget", title: widget.title, brief: null, rule, timezone, useBrowser: true, widgetId: widget.id, replaces: false };
      } else {
        const task = brief.trim().slice(0, 4_000);
        if (!task) return failure("no_brief", "The brief is empty.", "Say what each run should do.");
        const widget = refresh_widget_id ? await ownWidget(refresh_widget_id) : undefined;
        if (refresh_widget_id && !widget) return failure("not_found", "That widget doesn't exist.", "Use an id from your list of widgets, or null.");
        const replaced = replaces_schedule_id ? await getSchedule(owner.auth, replaces_schedule_id) : undefined;
        if (replaces_schedule_id && (!replaced || replaced.agentId !== owner.agentId)) return failure("not_found", "That schedule doesn't exist.", "Use an id from your list of scheduled tasks, or null.");

        const actions: ScheduleAction[] = [];
        for (const { action, fixed_arguments } of allowed_actions.slice(0, 5)) {
          const slug = action.trim().toUpperCase();
          const app = /^[A-Z0-9_]+$/.test(slug) ? appForAction(slug) : undefined;
          if (!app) return failure("unknown_action", `"${action.slice(0, 80)}" isn't an action in a supported app.`, "Use a name returned by app_find_actions.");
          // A read needs no permission, and listing it would only make the form look scarier than it is.
          if (isReadOnlyAction(slug, app.slug)) continue;
          const connection = await getAppConnection(owner.userId, app.slug).catch(() => undefined);
          if (connection?.status !== "connected") return failure("not_connected", `${app.name} isn't connected.`, `Call check_app_connection for ${app.name}, which shows the user a Connect card, and propose this again once it's connected.`);
          actions.push({ action: slug, fixed: cleanFixedArguments(fixed_arguments) });
        }
        const permissions = { actions, browser: (use_browser && browser_action?.trim().slice(0, 300)) || null };

        const shortTitle = title.trim().slice(0, 120) || "Scheduled task";
        // What this reply has read can end up in the brief, so a run of it mustn't have tools that reach other sites.
        const saved = await proposeSchedule(owner.auth, owner.agentId, { title: shortTitle, brief: task, rule, timezone, useBrowser: use_browser, isPrivate: guard.onPrivateData || priorPrivateData || !!replaced?.privateBrief, permissions, widgetId: widget?.id ?? null, replacesScheduleId: replaced?.id ?? null });
        if (!saved.ok) return proposalRefused(saved);
        const { id } = saved.data;
        proposal = { id, target: "task", title: shortTitle, brief: task, rule, timezone, useBrowser: use_browser, permissions, widgetId: widget?.id ?? null, replaces: !!replaced };
      }
      emit({ type: "schedule_proposal", proposal });
      return JSON.stringify({ ok: true, next: "The user can see the form, change the details and press Confirm. Say in one short sentence that it's ready to check, then end your reply. Nothing is scheduled until they confirm." });
    },
  });
}
