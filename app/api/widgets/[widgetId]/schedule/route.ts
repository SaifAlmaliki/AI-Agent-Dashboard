import { EMPTY_REPLY } from "@/lib/agent-runtime/protocol";
import { userMessage } from "@/lib/api/client";
import { saveAgentReply } from "@/lib/api/conversation";
import { changeWidgetSchedule, INVALID_SCHEDULE, scheduleChangeFromBody } from "@/lib/api/widgets";
import { describeRule } from "@/lib/schedules/rule";
import { routeSession } from "@/lib/session";

/** Changes when a widget updates, or pauses or resumes its updates. rca-api checks the schedule. `announce` is set when this came from a card in the chat, so the agent knows about a change later. */
export async function PATCH(request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { auth } = session;

  const body = scheduleChangeFromBody(await request.json().catch(() => null));
  if (!body) return Response.json({ error: INVALID_SCHEDULE }, { status: 400 });

  const result = await changeWidgetSchedule(auth, (await params).widgetId, body.change);
  if (!result.ok) return Response.json({ error: userMessage(result) }, { status: result.status });
  const { widget, moved, enabledChanged } = result.data;

  const message = !moved && !enabledChanged ? null : widget.scheduleEnabled ? `"${widget.title}" now updates: ${describeRule(widget.schedule!)} (${widget.timezone}).` : `Paused the updates for "${widget.title}". You can turn them back on under Scheduling.`;
  if (body.announce && message) {
    await saveAgentReply(auth, widget.agentId, { ...EMPTY_REPLY, content: message }).catch((err) => console.error("Couldn't save a schedule message", err));
  }
  return Response.json({ widget, message });
}
