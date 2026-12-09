import { EMPTY_REPLY } from "@/lib/agent-runtime/protocol";
import { userMessage } from "@/lib/api/client";
import { saveAgentReply } from "@/lib/api/conversation";
import { answerFromBody, answerSchedule, INVALID_SCHEDULE_DETAILS } from "@/lib/api/schedules";
import { confirmMessage } from "@/lib/schedules/message";
import { routeSession } from "@/lib/session";

/** The user answered a schedule card in the chat. Confirming is the only thing that creates a schedule; of two confirms exactly one wins. */
export async function POST(request: Request, { params }: { params: Promise<{ scheduleId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { auth } = session;

  const answer = answerFromBody(await request.json().catch(() => null));
  if (!answer) return Response.json({ error: INVALID_SCHEDULE_DETAILS }, { status: 400 });

  const result = await answerSchedule(auth, (await params).scheduleId, answer);
  if (!result.ok) return Response.json({ error: userMessage(result) }, { status: result.status });
  if ("declined" in result.data) return Response.json({ ok: true });

  const { schedule, nextRunAt } = result.data;
  const message = confirmMessage(schedule, nextRunAt);
  // The model reads this later, so it knows the schedule exists. A failure here doesn't undo it.
  await saveAgentReply(auth, schedule.agentId, { ...EMPTY_REPLY, content: message }).catch((err) => console.error("Couldn't save a schedule message", err));
  return Response.json({ ok: true, message });
}
