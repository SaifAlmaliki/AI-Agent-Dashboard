import { getApp } from "@/lib/apps/catalog";
import { AppsError, disconnectApp, getAppConnection, logAppsFailure, startAppConnection } from "@/lib/apps/composio";
import { getSession } from "@/lib/session";

type Params = { params: Promise<{ app: string }> };

/** Runs a request for one catalog app and the signed-in user. Composio's error text never reaches the browser. */
async function handle(params: Params["params"], failure: string, run: (userId: string, slug: string) => Promise<unknown>) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const app = getApp((await params).app);
  if (!app) return Response.json({ error: "We don't support that app." }, { status: 404 });

  try {
    return Response.json(await run(session.user.id, app.slug));
  } catch (err) {
    if (err instanceof AppsError) return Response.json({ error: err.message }, { status: 503 });
    logAppsFailure(failure, err);
    return Response.json({ error: `${failure} for ${app.name}. Please try again.` }, { status: 502 });
  }
}

/** Current status, which the connect flow polls while the user signs in. */
export function GET(_request: Request, { params }: Params) {
  return handle(params, "We couldn't check the connection", async (userId, slug) => ({ connection: await getAppConnection(userId, slug) }));
}

/** Starts connecting: returns the page where the user signs in. */
export function POST(_request: Request, { params }: Params) {
  return handle(params, "We couldn't start connecting", async (userId, slug) => ({ redirectUrl: await startAppConnection(userId, slug) }));
}

export function DELETE(_request: Request, { params }: Params) {
  return handle(params, "We couldn't disconnect", async (userId, slug) => {
    await disconnectApp(userId, slug);
    return { connection: await getAppConnection(userId, slug) };
  });
}
