import { orFailure } from "@/lib/api/client";
import { listWidgets } from "@/lib/api/widgets";
import { routeSession } from "@/lib/session";
import { catchUpWidgets } from "@/lib/widgets/refresh";
import { listWidgetRows } from "@/lib/widgets/store";

/** The widgets on a dashboard or from an agent. Looking at them is also what catches up any that missed an update. */
export async function GET(request: Request) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { user, auth } = session;

  const { searchParams } = new URL(request.url);
  const scope = { agentId: searchParams.get("agentId") ?? undefined, dashboardId: searchParams.get("dashboardId") ?? undefined };
  if (!scope.agentId && !scope.dashboardId) return Response.json({ error: "Say which widgets." }, { status: 400 });
  // The catch-up still reads the rows itself (until the widget refresh moves to rca-api), and a Postgres uuid column refuses other text.
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  if (![scope.agentId, scope.dashboardId].every((id) => !id || uuid.test(id))) return Response.json({ widgets: [] });

  await catchUpWidgets(await listWidgetRows(user.id, scope));
  // Read after the catch-up, so a widget it just started already shows as updating.
  const widgets = await orFailure(() => listWidgets(auth, scope));
  return widgets instanceof Response ? widgets : Response.json({ widgets }, { headers: { "Cache-Control": "no-store" } });
}
