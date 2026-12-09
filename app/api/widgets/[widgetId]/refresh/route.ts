import { z } from "zod";
import { getApiAuth, sessionOrFailure } from "@/lib/session";
import { startWidgetUpdate } from "@/lib/widgets/refresh";
import { getOwnedWidgetRow } from "@/lib/widgets/store";

/** The "Update now" button. Starts an update and returns, and the widget's polling picks up the result. */
export async function POST(_request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  const auth = await getApiAuth();
  if (!session || !auth) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = z.uuid().safeParse((await params).widgetId);
  const widget = id.success ? await getOwnedWidgetRow(session.user.id, id.data) : undefined;
  if (!widget || widget.status !== "active") return Response.json({ error: "This widget no longer exists." }, { status: 404 });
  if (!widget.refreshBrief) return Response.json({ error: "This widget has no update task." }, { status: 400 });

  await startWidgetUpdate(auth, widget);
  return Response.json({ ok: true });
}
