import { z } from "zod";
import { scheduleEditsSchema } from "@/lib/schedules/input";
import { confirmSchedule, declineSchedule } from "@/lib/schedules/service";
import { routeSession } from "@/lib/session";

const bodySchema = z.discriminatedUnion("answer", [z.object({ answer: z.literal("decline") }), z.object({ answer: z.literal("confirm"), schedule: scheduleEditsSchema })]);

/** The user answered a schedule card in the chat. Confirming is the only thing that creates a schedule. */
export async function POST(request: Request, { params }: { params: Promise<{ scheduleId: string }> }) {
  const session = await routeSession();
  if (session instanceof Response) return session;
  const { user, auth } = session;

  const id = z.uuid().safeParse((await params).scheduleId);
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!id.success || !body.success) return Response.json({ error: "Please check the schedule's details." }, { status: 400 });

  if (body.data.answer === "decline") {
    await declineSchedule(user.id, id.data);
    return Response.json({ ok: true });
  }
  const result = await confirmSchedule(auth, user.id, id.data, body.data.schedule);
  if (!result.ok) return Response.json({ error: result.message }, { status: result.status });
  return Response.json({ ok: true, message: result.schedule.message });
}
