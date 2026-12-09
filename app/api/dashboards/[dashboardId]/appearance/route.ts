import { z } from "zod";
import { expectOk, orFailure } from "@/lib/api/client";
import { INVALID_APPEARANCE_MESSAGE, appearanceFromBody, setDashboardAppearance } from "@/lib/api/dashboards";
import { getApiAuth, sessionOrFailure } from "@/lib/session";

/** Saves the dashboard's background and grid settings. rca-api checks them; `appearance: null` goes back to the default look. */
export async function PATCH(request: Request, { params }: { params: Promise<{ dashboardId: string }> }) {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  const auth = await getApiAuth();
  if (!session || !auth) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const dashboardId = z.uuid().safeParse((await params).dashboardId);
  const body = appearanceFromBody(await request.json().catch(() => null));
  if (!dashboardId.success || !body) return Response.json({ error: INVALID_APPEARANCE_MESSAGE }, { status: 400 });

  const saved = await orFailure(async () => expectOk(await setDashboardAppearance(auth, dashboardId.data, body.appearance)));
  return saved instanceof Response ? saved : Response.json({ ok: true });
}
