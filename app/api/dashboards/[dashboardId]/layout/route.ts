import { z } from "zod";
import { getSession } from "@/lib/session";
import { boxSchema, clampBox } from "@/lib/widgets/layout";
import { saveWidgetLayouts } from "@/lib/widgets/store";

const bodySchema = z.object({
  items: z.array(z.object({ id: z.uuid(), box: boxSchema })).max(200),
});

/** Saves where the dashboard's widgets sit. Sent after a drag or resize ends, with every widget that moved. */
export async function PUT(request: Request, { params }: { params: Promise<{ dashboardId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const dashboardId = z.uuid().safeParse((await params).dashboardId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!dashboardId.success || !body.success) return Response.json({ error: "That layout isn't valid." }, { status: 400 });

  await saveWidgetLayouts(
    session.user.id,
    dashboardId.data,
    body.data.items.map(({ id, box }) => ({ id, box: clampBox(box) })),
  );
  return Response.json({ ok: true });
}
