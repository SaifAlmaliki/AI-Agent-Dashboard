import { z } from "zod";
import { startScheduleRun } from "@/lib/schedules/service";
import { getOwnedSchedule } from "@/lib/schedules/store";
import { getSession } from "@/lib/session";

/** The "Run now" button. Starts a run and returns, and the panel's polling picks up the result. Works on a paused schedule, since the user asked for it. */
export async function POST(_request: Request, { params }: { params: Promise<{ scheduleId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = z.uuid().safeParse((await params).scheduleId);
  const schedule = id.success ? await getOwnedSchedule(session.user.id, id.data) : undefined;
  if (!schedule || schedule.status === "proposed" || schedule.status === "declined") return Response.json({ error: "This schedule no longer exists." }, { status: 404 });

  await startScheduleRun(schedule);
  return Response.json({ ok: true });
}
