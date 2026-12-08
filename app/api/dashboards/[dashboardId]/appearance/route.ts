import { z } from "zod";
import { expectOk, orFailure } from "@/lib/api/client";
import { setDashboardAppearance } from "@/lib/api/dashboards";
import { getApiAuth, sessionOrFailure } from "@/lib/session";
import { dashboardAppearanceSchema } from "@/lib/widgets/appearance";

/** `appearance: null` goes back to the default look. */
const bodySchema = z.object({ appearance: dashboardAppearanceSchema.nullable() });

/** Saves the dashboard's background and grid settings. */
export async function PATCH(request: Request, { params }: { params: Promise<{ dashboardId: string }> }) {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  const auth = await getApiAuth();
  if (!session || !auth) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const dashboardId = z.uuid().safeParse((await params).dashboardId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!dashboardId.success || !body.success) return Response.json({ error: "Some of those settings aren't valid." }, { status: 400 });

  const saved = await orFailure(async () => expectOk(await setDashboardAppearance(auth, dashboardId.data, body.data.appearance)));
  return saved instanceof Response ? saved : Response.json({ ok: true });
}
