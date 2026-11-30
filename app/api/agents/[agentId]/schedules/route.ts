import { getUserAgent } from "@/lib/agents";
import { getSchedulingView } from "@/lib/schedules/service";
import { getSession } from "@/lib/session";

const MAX_RUNS = 200;

/** The panel's Scheduling section: widget schedules, regular schedules and the run history. ?runs= asks for more history. */
export async function GET(request: Request, { params }: { params: Promise<{ agentId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const { agentId } = await params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return Response.json({ error: "This agent no longer exists." }, { status: 404 });

  const asked = Number(new URL(request.url).searchParams.get("runs"));
  const runs = Number.isInteger(asked) && asked > 0 ? Math.min(asked, MAX_RUNS) : 20;
  return Response.json(await getSchedulingView(session.user.id, agent.id, runs), { headers: { "Cache-Control": "no-store" } });
}
