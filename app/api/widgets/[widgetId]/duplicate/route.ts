import { z } from "zod";
import { widgetLimitError } from "@/lib/plan-limits";
import { getSession } from "@/lib/session";
import { boxSchema } from "@/lib/widgets/layout";
import { registerWidgetSchedule } from "@/lib/widgets/refresh";
import { duplicateWidgetRow, getOwnedWidgetRow, hasRoomForWidget, toWidgetRecords } from "@/lib/widgets/store";

const bodySchema = z.object({ layout: boxSchema.nullable().optional() }).nullable();

/**
 * Copies a widget onto the same dashboard, at the spot the grid found for it. A copy with an update task gets its own
 * schedule, so it's another paid agent run each time, which is why it counts toward the agent's widget limit.
 */
export async function POST(request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = z.uuid().safeParse((await params).widgetId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!id.success || !body.success) return Response.json({ error: "That widget can't be copied." }, { status: 400 });

  const source = await getOwnedWidgetRow(session.user.id, id.data);
  if (!source || source.status !== "active" || !source.design) return Response.json({ error: "This widget no longer exists." }, { status: 404 });
  if (!(await hasRoomForWidget({ userId: session.user.id, agentId: source.agentId }))) {
    return Response.json({ error: "This agent already has as many widgets as it can keep. Delete one first." }, { status: 409 });
  }

  const planLimit = await widgetLimitError(session.user.id);
  if (planLimit) return Response.json({ error: planLimit, limit: "widgets" }, { status: 402 });

  const copy = await duplicateWidgetRow(source, body.data?.layout ?? null);
  await registerWidgetSchedule(copy);
  const [widget] = await toWidgetRecords([copy]);
  return Response.json({ widget });
}
