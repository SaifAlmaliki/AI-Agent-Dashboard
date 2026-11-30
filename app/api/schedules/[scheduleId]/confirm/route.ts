import { z } from "zod";
import { scheduleEditsSchema } from "@/lib/schedules/input";
import { confirmSchedule, declineSchedule } from "@/lib/schedules/service";
import { getSession } from "@/lib/session";

const bodySchema = z.discriminatedUnion("answer", [z.object({ answer: z.literal("decline") }), z.object({ answer: z.literal("confirm"), schedule: scheduleEditsSchema })]);

/** The user answered a schedule card in the chat. Confirming is the only thing that creates a schedule. */
export async function POST(request: Request, { params }: { params: Promise<{ scheduleId: string }> }) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = z.uuid().safeParse((await params).scheduleId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!id.success || !body.success) return Response.json({ error: "Please check the schedule's details." }, { status: 400 });

  if (body.data.answer === "decline") {
    await declineSchedule(session.user.id, id.data);
    return Response.json({ ok: true });
  }
  const result = await confirmSchedule(session.user.id, id.data, body.data.schedule);
  if (!result.ok) return Response.json({ error: result.message }, { status: result.status });
  return Response.json({ ok: true, message: result.schedule.message });
}
