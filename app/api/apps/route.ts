import { AppsError, areAppsAvailable, getAppConnections, logAppsFailure } from "@/lib/apps/composio";
import { getSession } from "@/lib/session";

/** The signed-in user's connections, straight from Composio. */
export async function GET() {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });
  if (!areAppsAvailable()) return Response.json({ error: "App connections aren't set up yet." }, { status: 503 });

  try {
    return Response.json({ connections: await getAppConnections(session.user.id) });
  } catch (err) {
    if (!(err instanceof AppsError)) logAppsFailure("Listing app connections failed", err);
    return Response.json({ error: "We couldn't load your apps. Please try again." }, { status: 502 });
  }
}
