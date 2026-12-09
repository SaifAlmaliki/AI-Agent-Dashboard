import { getSchedule, MISSING_SCHEDULE } from "@/lib/api/schedules";
import { orFailure } from "@/lib/api/client";
import { startScheduleRun } from "@/lib/schedules/service";
import { routeSession } from "@/lib/session";

/** The "Run now" button. Starts a run and returns, and the panel's polling picks up the result. Works on a paused schedule, since the user asked for it. */
export async function POST(_request: Request, { params }: { params: Promise<{ scheduleId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { user, auth } = session;

  const { scheduleId } = await params;
  const schedule = await orFailure(() => getSchedule(auth, scheduleId));
  if (schedule instanceof Response) return schedule;
  if (!schedule || schedule.status === "proposed" || schedule.status === "declined") return Response.json({ error: MISSING_SCHEDULE }, { status: 404 });

  await startScheduleRun(user.id, schedule);
  return Response.json({ ok: true });
}
