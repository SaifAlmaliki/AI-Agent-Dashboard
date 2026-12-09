import { expectOk, orFailure } from "@/lib/api/client";
import { changesFromBody, deleteWidget, INVALID_SETTINGS, updateWidget } from "@/lib/api/widgets";
import { routeSession } from "@/lib/session";

type Params = { params: Promise<{ widgetId: string }> };

/**
 * Switches a widget between its three sizes (they're all built already, so this only saves the choice), saves the user's
 * restyling (`appearance: null` resets the widget to its design as picked), or locks it in place. rca-api checks the settings.
 */
export async function PATCH(request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const changes = changesFromBody(await request.json().catch(() => null));
  if (!changes) return Response.json({ error: INVALID_SETTINGS }, { status: 400 });

  const widget = await orFailure(async () => expectOk(await updateWidget(session.auth, (await params).widgetId, changes)));
  return widget instanceof Response ? widget : Response.json({ ok: true, widget });
}

/** Deletes a widget everywhere. */
export async function DELETE(_request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const deleted = await orFailure(async () => expectOk(await deleteWidget(session.auth, (await params).widgetId)));
  return deleted instanceof Response ? deleted : Response.json({ ok: true });
}
