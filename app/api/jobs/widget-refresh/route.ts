import { z } from "zod";
import { wasRunHandled } from "@/lib/agent-tasks";
import { isUserActive } from "@/lib/auth/users";
import { verifyJobSignature } from "@/lib/jobs";
import { claimWidgetUpdate, runWidgetUpdate } from "@/lib/widgets/refresh";
import { getWidgetRow } from "@/lib/widgets/store";

/** On platforms that cap request time, this is the longest job the host allows. */
export const maxDuration = 1800;

const bodySchema = z.object({ widgetId: z.uuid() });

/** Called by a widget's schedule in CloudHike Jobs. The signature proves that, and the widget row says whose it is. */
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

  const widget = await getWidgetRow(body.data.widgetId);
  // A schedule that outlived its widget because deleting it failed, or one that couldn't be paused. There's nothing to do.
  if (!widget || widget.status !== "active" || !widget.scheduleEnabled) return Response.json({ skipped: true });
  if (!(await isUserActive(widget.userId))) return Response.json({ skipped: true, reason: "user_disabled" });

  // Jobs can deliver a run twice, such as after a worker restart, and repeating it would run the task again.
  const runId = request.headers.get("x-cloudhike-run-id");
  if (runId && (await wasRunHandled(runId))) return Response.json({ skipped: true });

  // Null if an update is already going, or if this is a run delivered twice.
  const task = await claimWidgetUpdate(widget, "running", runId);
  if (!task) return Response.json({ skipped: true });

  await runWidgetUpdate(task, widget);
  return Response.json({ status: "finished" });
}
