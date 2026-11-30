import { z } from "zod";
import { getSession } from "@/lib/session";
import { dashboardAppearanceSchema } from "@/lib/widgets/appearance";
import { setDashboardAppearance } from "@/lib/widgets/store";

/** `appearance: null` goes back to the default look. */
const bodySchema = z.object({ appearance: dashboardAppearanceSchema.nullable() });

/** Saves the dashboard's background and grid settings. */
export async function PATCH(request: Request, { params }: { params: Promise<{ dashboardId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const dashboardId = z.uuid().safeParse((await params).dashboardId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!dashboardId.success || !body.success) return Response.json({ error: "Some of those settings aren't valid." }, { status: 400 });

  const saved = await setDashboardAppearance(dashboardId.data, session.user.id, body.data.appearance);
  return saved ? Response.json({ ok: true }) : Response.json({ error: "This dashboard no longer exists." }, { status: 404 });
}
