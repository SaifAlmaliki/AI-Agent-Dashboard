import { expectOk, orFailure } from "@/lib/api/client";
import { INVALID_LAYOUT, itemsFromBody, saveLayout } from "@/lib/api/widgets";
import { routeSession } from "@/lib/session";

/** Saves where the dashboard's widgets sit. Sent after a drag or resize ends, with every widget that moved. rca-api checks the boxes. */
export async function PUT(request: Request, { params }: { params: Promise<{ dashboardId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const items = itemsFromBody(await request.json().catch(() => null));
  if (!items) return Response.json({ error: INVALID_LAYOUT }, { status: 400 });

  const saved = await orFailure(async () => expectOk(await saveLayout(session.auth, (await params).dashboardId, items)));
  return saved instanceof Response ? saved : Response.json({ ok: true });
}
