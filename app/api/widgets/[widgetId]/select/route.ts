import { z } from "zod";
import { saveAgentReply } from "@/lib/agent-messages";
import { EMPTY_REPLY } from "@/lib/agent-runtime/protocol";
import { MISSING_AGENT, getUserAgent } from "@/lib/api/agents";
import { orFailure } from "@/lib/api/client";
import { getActiveDashboard } from "@/lib/dashboards";
import { getApiAuth, sessionOrFailure } from "@/lib/session";
import { applyWidgetEdit } from "@/lib/widgets/edit";
import { registerWidgetSchedule } from "@/lib/widgets/refresh";
import { chosenDesign, MAX_PROPOSED_DESIGNS } from "@/lib/widgets/spec";
import { describeRule, type ScheduleProposal } from "@/lib/schedules/rule";
import { activateWidget, getOwnedWidgetRow, hasRoomForWidget, toWidgetRecords } from "@/lib/widgets/store";

const bodySchema = z.object({ design: z.number().int().min(0).max(MAX_PROPOSED_DESIGNS - 1) });

/**
 * The user picked a design. Puts the widget on their active dashboard at Medium, and starts
 * its schedule. The activate step only works on a proposal, so a second pick or another tab can't add it twice.
 * A proposal that edits an existing widget changes that widget instead.
 */
export async function POST(request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  const auth = await getApiAuth();
  if (!session || !auth) return Response.json({ error: "Please sign in again." }, { status: 401 });
  const userId = session.user.id;

  const id = z.uuid().safeParse((await params).widgetId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!id.success || !body.success) return Response.json({ error: "That design isn't available." }, { status: 400 });

  const proposal = await getOwnedWidgetRow(userId, id.data);
  const chosen = proposal?.proposedDesigns[body.data.design];
  if (!proposal || !chosen) return Response.json({ error: "These designs are no longer available. Ask the agent to make new ones." }, { status: 404 });
  if (proposal.status !== "proposed") return Response.json({ error: "You've already picked a design for this widget." }, { status: 409 });

  const agent = await orFailure(() => getUserAgent(auth, proposal.agentId));
  if (agent instanceof Response) return agent;
  if (!agent) return Response.json({ error: MISSING_AGENT }, { status: 404 });

  if (proposal.editsWidgetId) {
    const edited = await applyWidgetEdit(proposal, body.data.design);
    if (edited.status === "gone") return Response.json({ error: "This widget was deleted, so there's nothing to change." }, { status: 404 });
    if (edited.status === "done") return Response.json({ error: "You've already applied this change." }, { status: 409 });
    const message = `Updated "${edited.widget.title}". Your dashboard shows the new version now.`;
    await saveAgentReply({ agentId: agent.id, userId }, { ...EMPTY_REPLY, content: message }).catch((err) => console.error("Couldn't save a widget message", err));
    const [record] = await toWidgetRecords([edited.widget]);
    return Response.json({ widget: record, message });
  }

  const dashboard = await orFailure(() => getActiveDashboard(auth));
  if (dashboard instanceof Response) return dashboard;
  if (!dashboard) return Response.json({ error: "Create a dashboard first." }, { status: 400 });
  if (!(await hasRoomForWidget({ userId, agentId: agent.id }))) return Response.json({ error: "This agent has the most widgets it can have. Delete one first." }, { status: 400 });

  const widget = await activateWidget(proposal.id, userId, { dashboardId: dashboard.id, chosenDesign: body.data.design, design: chosenDesign(chosen, proposal.data) });
  if (!widget) return Response.json({ error: "You've already picked a design for this widget." }, { status: 409 });

  await registerWidgetSchedule(widget);

  const schedule: ScheduleProposal | null =
    widget.refreshBrief && widget.schedule
      ? { id: widget.id, target: "widget", title: widget.title, brief: null, rule: widget.schedule, timezone: widget.timezone, useBrowser: true, widgetId: widget.id, replaces: false }
      : null;
  const updates = schedule ? `To keep it current, I've set it to update ${describeRule(schedule.rule).replace(/^[A-Z]/, (first) => first.toLowerCase())}. You can change that below. ` : "";
  const message = `Added "${widget.title}" to your ${dashboard.name} dashboard at Medium size. ${updates}You can change its size or delete it from its menu.`;
  const cards = schedule ? [{ kind: "schedule" as const, proposal: schedule }] : [];
  // The model reads this later, so it knows the widget exists. A failure here doesn't undo the widget.
  await saveAgentReply({ agentId: agent.id, userId }, { ...EMPTY_REPLY, content: message, cards }).catch((err) => console.error("Couldn't save a widget message", err));

  const [record] = await toWidgetRecords([widget]);
  return Response.json({ widget: record, message, cards });
}
