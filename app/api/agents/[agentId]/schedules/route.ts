import { ownedAgent } from "@/lib/agent-route";
import { orFailure } from "@/lib/api/client";
import { getSchedulingView } from "@/lib/api/schedules";
import { catchUpSchedules } from "@/lib/schedules/service";

const MAX_RUNS = 200;

/**
 * The panel's Scheduling section: widget schedules, regular schedules and the run history. ?runs= asks for more history.
 * rca-api's view is a pure read; what is due is still started here, by `catchUpSchedules`, until the worker does it (Task 16).
 */
export async function GET(request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const owned = await ownedAgent((await params).agentId);
  if (owned instanceof Response) return owned;

  const asked = Number(new URL(request.url).searchParams.get("runs"));
  const runs = Number.isInteger(asked) && asked > 0 ? Math.min(asked, MAX_RUNS) : 20;
  await catchUpSchedules(owned.auth, owned.user.id, owned.agent.id);
  const view = await orFailure(() => getSchedulingView(owned.auth, owned.agent.id, runs));
  return view instanceof Response ? view : Response.json(view, { headers: { "Cache-Control": "no-store" } });
}
