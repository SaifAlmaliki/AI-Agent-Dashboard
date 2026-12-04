import { z } from "zod";
import { wasRunHandled } from "@/lib/agent-tasks";
import { isUserActive } from "@/lib/auth/users";
import { verifyJobSignature } from "@/lib/jobs";
import { fireScheduleFromJobs } from "@/lib/schedules/service";
import { getScheduleRow } from "@/lib/schedules/store";

/** On platforms that cap request time, this is the longest job the host allows. */
export const maxDuration = 1800;

const bodySchema = z.object({ scheduleId: z.uuid() });

/** Called by a scheduled task's cron schedule in CloudHike Jobs. The signature proves that, and the schedule row says whose it is. */
export async function POST(request: Request) {
  const raw = await request.text();
  if (!verifyJobSignature(raw, request.headers.get("x-cloudhike-signature"))) {
    return Response.json({ error: "Bad signature." }, { status: 401 });
  }
  let json: unknown;
  try {
    json = JSON.parse(raw);
  } catch {
    json = null;
  }
  const body = bodySchema.safeParse(json);
  if (!body.success) return Response.json({ error: "Bad request." }, { status: 400 });

  const schedule = await getScheduleRow(body.data.scheduleId);
  // Deleted, finished or paused, with a Jobs schedule that couldn't be stopped. There's nothing to do.
  if (!schedule || schedule.status !== "active" || !schedule.enabled) return Response.json({ skipped: true });
  if (!(await isUserActive(schedule.userId))) return Response.json({ skipped: true, reason: "user_disabled" });

  // Jobs can deliver a run twice, such as after a worker restart, and repeating it would run the task again.
  const runId = request.headers.get("x-cloudhike-run-id");
  if (runId && (await wasRunHandled(runId))) return Response.json({ skipped: true });

  const ran = await fireScheduleFromJobs(schedule, runId);
  return Response.json(ran ? { status: "finished" } : { skipped: true });
}
