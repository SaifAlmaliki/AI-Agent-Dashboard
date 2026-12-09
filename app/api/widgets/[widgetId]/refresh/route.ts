import { expectOk, orFailure } from "@/lib/api/client";
import { refreshWidget } from "@/lib/api/widgets";
import { routeSession } from "@/lib/session";

/** The "Update now" button. Queues an update and returns: rca-jobs hands it to the web app to run, and the widget's polling picks up the result. */
export async function POST(_request: Request, { params }: { params: Promise<{ widgetId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const queued = await orFailure(async () => expectOk(await refreshWidget(session.auth, (await params).widgetId)));
  return queued instanceof Response ? queued : Response.json({ ok: true });
}
