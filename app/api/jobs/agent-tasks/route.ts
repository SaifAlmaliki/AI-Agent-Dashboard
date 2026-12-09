import { after } from "next/server";
import { z } from "zod";
import { userMessage } from "@/lib/api/client";
import { claimTask } from "@/lib/api/tasks";
import { runClaimedTask } from "@/lib/jobs/run-task";
import { SIGNATURE_HEADER, verifyJobSignature } from "@/lib/jobs/signature";
import { readCapped } from "@/lib/rca/proxy-path";

/** The longest a background run may last on hosts that cap request time; `next start` has no limit. */
export const maxDuration = 1800;

const bodySchema = z.object({ taskId: z.uuid(), runToken: z.string().min(1) });

/** The body is a task id and a run token (about half a KB); anything bigger is refused before it is hashed. */
const BODY_MAX_BYTES = 8 * 1024;

/**
 * Called by rca-jobs (and rca-api's kick), not the browser; the signature proves that. Claims the task through rca-api
 * with the run token, answers at once, and runs the agent after the response. The token is for this one task, so
 * everything the run does is scoped to it.
 */
export async function POST(request: Request) {
  const raw = await readCapped(request.body, BODY_MAX_BYTES);
  if (raw === null) return Response.json({ error: "The request is too large." }, { status: 413 });
  if (!verifyJobSignature(raw, request.headers.get(SIGNATURE_HEADER), process.env.JOBS_SIGNING_SECRET)) {
    return Response.json({ error: "Bad signature." }, { status: 401 });
  }
  let json: unknown;
  try {
    json = JSON.parse(raw);
  } catch {
    json = null;
  }
  const body = bodySchema.safeParse(json);
  if (!body.success) return Response.json({ error: "Bad request." }, { status: 400 });

  const auth = { bearer: body.data.runToken };
  const claim = await claimTask(auth, body.data.taskId);
  if (!claim.ok) {
    // 409: another delivery has it. 401: its owner was disabled after the dispatch, or the run token was refused
    // (the run token's secret differing between rca-jobs and rca-api looks the same), so the log names the task. Neither is retried.
    if (claim.status === 401) console.warn("Skipped a background task: rca-api refused its run token", { taskId: body.data.taskId });
    if (claim.status === 409 || claim.status === 401) return Response.json({ skipped: true });
    return Response.json({ error: userMessage(claim) }, { status: claim.status });
  }

  after(() => runClaimedTask(auth, claim.data));
  return Response.json({ accepted: true }, { status: 202 });
}
