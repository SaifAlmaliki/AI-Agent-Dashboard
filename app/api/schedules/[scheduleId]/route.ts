import { userMessage } from "@/lib/api/client";
import { changeFromBody, changeSchedule, deleteSchedule, INVALID_SCHEDULE_DETAILS } from "@/lib/api/schedules";
import { routeSession } from "@/lib/session";

type Params = { params: Promise<{ scheduleId: string }> };

/** Pauses, resumes or edits a schedule. rca-api checks the form and says what's wrong with it. */
export async function PATCH(request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const change = changeFromBody(await request.json().catch(() => null));
  if (!change) return Response.json({ error: INVALID_SCHEDULE_DETAILS }, { status: 400 });

  const result = await changeSchedule(session.auth, (await params).scheduleId, change);
  if (!result.ok) return Response.json({ error: userMessage(result) }, { status: result.status });
  return Response.json({ ok: true });
}

/** Deletes a schedule. Its past runs stay in the history. One that is already gone is as good as deleted. */
export async function DELETE(_request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const result = await deleteSchedule(session.auth, (await params).scheduleId);
  if (!result.ok && result.status !== 404) return Response.json({ error: userMessage(result) }, { status: result.status });
  return Response.json({ ok: true });
}
