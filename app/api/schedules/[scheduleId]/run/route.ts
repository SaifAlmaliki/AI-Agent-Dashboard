import { expectOk, orFailure } from "@/lib/api/client";
import { runSchedule } from "@/lib/api/schedules";
import { routeSession } from "@/lib/session";

/** The "Run now" button. Queues a run and returns: rca-jobs hands it to the web app to run, and the panel's polling picks up the result. Works on a paused schedule, since the user asked for it. */
export async function POST(_request: Request, { params }: { params: Promise<{ scheduleId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const queued = await orFailure(async () => expectOk(await runSchedule(session.auth, (await params).scheduleId)));
  return queued instanceof Response ? queued : Response.json({ ok: true });
}
