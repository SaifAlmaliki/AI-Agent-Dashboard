import { z } from "zod";
import { EMPTY_REPLY } from "@/lib/agent-runtime/protocol";
import { orFailure, userMessage } from "@/lib/api/client";
import { saveAgentReply } from "@/lib/api/conversation";
import { DESIGN_UNAVAILABLE, DESIGNS_GONE, getWidget, selectWidgetDesign } from "@/lib/api/widgets";
import { getActiveDashboard } from "@/lib/dashboards";
import { describeRule, type ScheduleProposal } from "@/lib/schedules/rule";
import { routeSession } from "@/lib/session";
import { chosenDesign, MAX_PROPOSED_DESIGNS } from "@/lib/widgets/spec";

const bodySchema = z.object({ design: z.number().int().min(0).max(MAX_PROPOSED_DESIGNS - 1) });

/**
 * The user picked a design. rca-api puts the widget on their active dashboard at Medium, or, for a proposal that edits a
 * widget, changes that widget instead; of two picks of one proposal (a second click, another tab) exactly one wins. This
 * route settles the picked design's form for the data it will show, and tells the agent what happened.
 */
export async function POST(request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { auth } = session;

  const id = (await params).widgetId;
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!body.success) return Response.json({ error: DESIGN_UNAVAILABLE }, { status: 400 });

  const proposal = await orFailure(() => getWidget(auth, id));
  if (proposal instanceof Response) return proposal;
  const chosen = proposal?.proposedDesigns[body.data.design];
  if (!proposal || !chosen) return Response.json({ error: DESIGNS_GONE }, { status: 404 });

  // An edit that keeps the widget's data draws the chosen design with that data. A widget that is gone is rca-api's 404.
  const target = proposal.editsWidgetId;
  const shown = target && !proposal.editFields?.includes("data") ? await orFailure(() => getWidget(auth, target)) : proposal;
  if (shown instanceof Response) return shown;
  const dashboard = target ? undefined : await orFailure(() => getActiveDashboard(auth));
  if (dashboard instanceof Response) return dashboard;

  const picked = await selectWidgetDesign(auth, id, { design: body.data.design, resolvedDesign: chosenDesign(chosen, (shown ?? proposal).data), dashboardId: dashboard?.id });
  if (!picked.ok) return Response.json({ error: userMessage(picked) }, { status: picked.status });
  const { kind, widget } = picked.data;

  if (kind === "edited") {
    const message = `Updated "${widget.title}". Your dashboard shows the new version now.`;
    await saveAgentReply(auth, proposal.agentId, { ...EMPTY_REPLY, content: message }).catch((err) => console.error("Couldn't save a widget message", err));
    return Response.json({ widget, message });
  }

  const schedule: ScheduleProposal | null = widget.schedule
    ? { id: widget.id, target: "widget", title: widget.title, brief: null, rule: widget.schedule, timezone: widget.timezone, useBrowser: true, widgetId: widget.id, replaces: false }
    : null;
  const updates = schedule ? `To keep it current, I've set it to update ${describeRule(schedule.rule).replace(/^[A-Z]/, (first) => first.toLowerCase())}. You can change that below. ` : "";
  const message = `Added "${widget.title}" to your ${dashboard!.name} dashboard at Medium size. ${updates}You can change its size or delete it from its menu.`;
  const cards = schedule ? [{ kind: "schedule" as const, proposal: schedule }] : [];
  // The model reads this later, so it knows the widget exists. A failure here doesn't undo the widget.
  await saveAgentReply(auth, proposal.agentId, { ...EMPTY_REPLY, content: message, cards }).catch((err) => console.error("Couldn't save a widget message", err));
  return Response.json({ widget, message, cards });
}
