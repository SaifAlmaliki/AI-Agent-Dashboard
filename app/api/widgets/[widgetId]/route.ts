import { z } from "zod";
import { getSession } from "@/lib/session";
import { widgetAppearanceSchema } from "@/lib/widgets/appearance";
import { removeWidgetSchedule } from "@/lib/widgets/refresh";
import { deleteWidgetRow, setWidgetCustomization, setWidgetSize, toWidgetRecords } from "@/lib/widgets/store";
import { WIDGET_SIZES } from "@/lib/widgets/spec";

type Params = { params: Promise<{ widgetId: string }> };

const idSchema = z.uuid();
/** `appearance: null` resets the widget to its design as picked. */
const patchSchema = z
  .object({
    size: z.enum(WIDGET_SIZES).optional(),
    appearance: widgetAppearanceSchema.nullable().optional(),
    locked: z.boolean().optional(),
  })
  .refine((body) => body.size !== undefined || body.appearance !== undefined || body.locked !== undefined);

/**
 * Switches a widget between its three sizes (they're all built already, so this only saves the choice), saves the user's
 * restyling, or locks it in place.
 */
export async function PATCH(request: Request, { params }: Params) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = idSchema.safeParse((await params).widgetId);
  const body = patchSchema.safeParse(await request.json().catch(() => null));
  if (!id.success || !body.success) return Response.json({ error: "Some of those settings aren't valid." }, { status: 400 });

  const { size, appearance, locked } = body.data;
  if (size && !(await setWidgetSize(id.data, session.user.id, size))) return Response.json({ error: "This widget no longer exists." }, { status: 404 });
  if (appearance === undefined && locked === undefined) return Response.json({ ok: true });

  const row = await setWidgetCustomization(id.data, session.user.id, { appearance, locked });
  if (!row) return Response.json({ error: "This widget no longer exists." }, { status: 404 });
  const [widget] = await toWidgetRecords([row]);
  return Response.json({ ok: true, widget });
}

/** Deletes a widget everywhere, and stops its scheduled updates. */
export async function DELETE(_request: Request, { params }: Params) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });

  const id = idSchema.safeParse((await params).widgetId);
  if (!id.success) return Response.json({ error: "This widget no longer exists." }, { status: 404 });

  const deleted = await deleteWidgetRow(id.data, session.user.id);
  if (deleted) await removeWidgetSchedule(deleted);
  return Response.json({ ok: true });
}
