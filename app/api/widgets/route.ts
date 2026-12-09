import { orFailure } from "@/lib/api/client";
import { listWidgets } from "@/lib/api/widgets";
import { routeSession } from "@/lib/session";

/** The widgets on a dashboard or from an agent. A pure read: updates that missed their time are queued by the rca-jobs worker. */
export async function GET(request: Request) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const { searchParams } = new URL(request.url);
  const scope = { agentId: searchParams.get("agentId") ?? undefined, dashboardId: searchParams.get("dashboardId") ?? undefined };
  if (!scope.agentId && !scope.dashboardId) return Response.json({ error: "Say which widgets." }, { status: 400 });

  const widgets = await orFailure(() => listWidgets(session.auth, scope));
  return widgets instanceof Response ? widgets : Response.json({ widgets }, { headers: { "Cache-Control": "no-store" } });
}
