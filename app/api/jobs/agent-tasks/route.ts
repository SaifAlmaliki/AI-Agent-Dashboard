import { z } from "zod";
import { getUserAgent } from "@/lib/agents";
import { describeRunError } from "@/lib/agent-runtime/errors";
import { getJobTimeoutSeconds } from "@/lib/agent-runtime/limits";
import { streamAgentReply } from "@/lib/agent-runtime/run";
import { claimTask, finishTask } from "@/lib/agent-tasks";
import { isUserActive } from "@/lib/auth/users";
import { verifyJobSignature } from "@/lib/jobs";
import { runScheduledTask } from "@/lib/schedules/service";
import { getScheduleRow } from "@/lib/schedules/store";
import { runWidgetUpdate } from "@/lib/widgets/refresh";
import { getWidgetRow } from "@/lib/widgets/store";

/** On platforms that cap request time, this is the longest job the host allows. */
export const maxDuration = 1800;

const bodySchema = z.object({ taskId: z.uuid() });

/** Called by CloudHike Jobs, not the browser. The signature proves that, and the task row says whose it is. */
export async function POST(request: Request) {
  const raw = await request.text();
  if (!verifyJobSignature(raw, request.headers.get("x-cloudhike-signature"))) {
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

  const task = await claimTask(body.data.taskId);
  if (!task) return Response.json({ skipped: true });

  if (!(await isUserActive(task.userId))) {
    await finishTask(task.id, { error: "Skipped: this account is disabled." });
    return Response.json({ skipped: true, reason: "user_disabled" });
  }

  if (task.source === "schedule") {
    const schedule = task.scheduleId ? await getScheduleRow(task.scheduleId) : undefined;
    if (!schedule) {
      await finishTask(task.id, { error: "This schedule no longer exists." });
      return Response.json({ status: "failed" });
    }
    await runScheduledTask(task, schedule);
    return Response.json({ status: "finished" });
  }

  if (task.source === "widget") {
    const widget = task.widgetId ? await getWidgetRow(task.widgetId) : undefined;
    if (!widget) {
      await finishTask(task.id, { error: "This widget no longer exists." });
      return Response.json({ status: "failed" });
    }
    await runWidgetUpdate(task, widget);
    return Response.json({ status: "finished" });
  }

  try {
    const agent = await getUserAgent(task.userId, task.agentId);
    if (!agent) {
      await finishTask(task.id, { error: "This agent no longer exists." });
      return Response.json({ status: "failed" });
    }

    // Just under the job's own limit, so the failure gets recorded here rather than the job cutting us off.
    const signal = AbortSignal.timeout((getJobTimeoutSeconds() - 10) * 1000);
    const reply = streamAgentReply(
      agent,
      [{ role: "user", content: task.prompt }],
      signal,
      { mode: "background", useBrowser: true, source: "task" },
    );

    // Text before a tool call is commentary, so the result is what the agent wrote last.
    let result = "";
    for await (const event of reply) {
      if (event.type === "tool") result = "";
      else if (event.type === "text") result += event.delta;
    }

    if (result.trim()) await finishTask(task.id, { result });
    else await finishTask(task.id, { error: "The agent finished without writing a result." });
    return Response.json({ status: "finished" });
  } catch (err) {
    await finishTask(task.id, { error: describeRunError(err, task.agentId) });
    return Response.json({ status: "failed" });
  }
}
