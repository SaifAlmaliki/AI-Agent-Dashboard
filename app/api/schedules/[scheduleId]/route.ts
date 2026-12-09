import { z } from "zod";
import { orFailure } from "@/lib/api/client";
import { scheduleEditsSchema } from "@/lib/schedules/input";
import { deleteSchedule, editSchedule, setScheduleEnabled } from "@/lib/schedules/service";
import { getOwnedSchedule } from "@/lib/schedules/store";
import { routeSession } from "@/lib/session";

type Params = { params: Promise<{ scheduleId: string }> };

const patchSchema = z.union([z.object({ enabled: z.boolean() }), scheduleEditsSchema]);

async function findConfirmed(userId: string, rawId: string) {
  const id = z.uuid().safeParse(rawId);
  const schedule = id.success ? await getOwnedSchedule(userId, id.data) : undefined;
  return schedule && (schedule.status === "active" || schedule.status === "finished") ? schedule : undefined;
}

/** Pauses, resumes or edits a schedule. */
export async function PATCH(request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { user, auth } = session;

  const schedule = await findConfirmed(user.id, (await params).scheduleId);
  if (!schedule) return Response.json({ error: "This schedule no longer exists." }, { status: 404 });
  const body = patchSchema.safeParse(await request.json().catch(() => null));
  if (!body.success) return Response.json({ error: "Please check the schedule's details." }, { status: 400 });

  const result = await orFailure(() => ("enabled" in body.data ? setScheduleEnabled(schedule, body.data.enabled) : editSchedule(auth, schedule, body.data)));
  if (result instanceof Response) return result;
  if (!result.ok) return Response.json({ error: result.message }, { status: result.status });
  return Response.json({ ok: true });
}

/** Deletes a schedule and stops it in Jobs. Its past runs stay in the history. */
export async function DELETE(_request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const schedule = await findConfirmed(session.user.id, (await params).scheduleId);
  if (schedule) await deleteSchedule(schedule);
  return Response.json({ ok: true });
}
