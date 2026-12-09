import { expectOk, orFailure } from "@/lib/api/client";
import { duplicateWidget, layoutFromBody } from "@/lib/api/widgets";
import { routeSession } from "@/lib/session";

/**
 * Copies a widget onto the same dashboard, at the spot the grid found for it. It counts toward the agent's widget cap
 * (rca-api answers 409 when it's full).
 */
export async function POST(request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const layout = layoutFromBody(await request.json().catch(() => null));
  const widget = await orFailure(async () => expectOk(await duplicateWidget(session.auth, (await params).widgetId, layout)));
  return widget instanceof Response ? widget : Response.json({ widget });
}
