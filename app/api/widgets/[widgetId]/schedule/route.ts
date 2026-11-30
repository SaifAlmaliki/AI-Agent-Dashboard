import { z } from "zod";
import { saveAgentReply } from "@/lib/agent-messages";
import { EMPTY_REPLY } from "@/lib/agent-runtime/protocol";
import { describeRule, normalizeRule, ruleProblem, scheduleRuleSchema, type ScheduleRule } from "@/lib/schedules/rule";
import { getSession } from "@/lib/session";
import { changeWidgetSchedule } from "@/lib/widgets/refresh";
import { getOwnedWidgetRow, toWidgetRecords } from "@/lib/widgets/store";

const bodySchema = z.object({
  rule: scheduleRuleSchema.transform((rule) => normalizeRule(rule as ScheduleRule)).optional(),
  timezone: z.string().max(64).optional(),
  enabled: z.boolean().optional(),
  /** Set when this came from a card in the chat, so the agent knows about a change later. */
  announce: z.boolean().optional(),
});

/** Changes when a widget updates, or pauses or resumes its updates. */
export async function PATCH(request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = z.uuid().safeParse((await params).widgetId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!id.success || !body.success) return Response.json({ error: "Please check the schedule's details." }, { status: 400 });

  const widget = await getOwnedWidgetRow(session.user.id, id.data);
  if (!widget || widget.status !== "active") return Response.json({ error: "This widget no longer exists." }, { status: 404 });
  if (!widget.refreshBrief || !widget.schedule) return Response.json({ error: "This widget has no update task to schedule." }, { status: 400 });

  const rule = body.data.rule ?? widget.schedule;
  const timezone = body.data.timezone ?? widget.timezone;
  // A one-time update would leave a card that silently stops.
  if (rule.kind === "once") return Response.json({ error: "A widget's updates need to repeat." }, { status: 400 });
  const problem = ruleProblem(rule, timezone, widget.id);
  if (problem) return Response.json({ error: problem }, { status: 400 });

  let changed;
  try {
    changed = await changeWidgetSchedule(widget, { rule, timezone, enabled: body.data.enabled });
  } catch (err) {
    console.error("Jobs refused a widget's schedule change", { status: (err as { status?: unknown })?.status });
    return Response.json({ error: "The scheduling service refused this, so nothing changed. You may have reached your plan's limit on schedules." }, { status: 502 });
  }

  const [record] = await toWidgetRecords([changed]);
  const moved = JSON.stringify(rule) !== JSON.stringify(widget.schedule) || timezone !== widget.timezone;
  const message = !moved && changed.scheduleEnabled === widget.scheduleEnabled ? null : changed.scheduleEnabled ? `"${changed.title}" now updates: ${describeRule(rule)} (${timezone}).` : `Paused the updates for "${changed.title}". You can turn them back on under Scheduling.`;
  if (body.data.announce && message) {
    await saveAgentReply({ agentId: changed.agentId, userId: session.user.id }, { ...EMPTY_REPLY, content: message }).catch((err) => console.error("Couldn't save a schedule message", err));
  }
  return Response.json({ widget: record, message });
}
