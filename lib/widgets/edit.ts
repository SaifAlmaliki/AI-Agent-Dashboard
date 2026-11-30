import type { Widget } from "@/db";
import { registerWidgetSchedule, removeWidgetSchedule } from "@/lib/widgets/refresh";
import { chosenDesign } from "@/lib/widgets/spec";
import { commitWidgetEdit, getOwnedWidgetRow } from "@/lib/widgets/store";

type EditResult = { status: "applied"; widget: Widget } | { status: "gone" } | { status: "done" };

/**
 * The user accepted an edit. Only the fields it set out to change move, so data from an update that ran since the card
 * appeared survives. Private flags only ever go up here: a later update lowers them once it has really read public data.
 */
export async function applyWidgetEdit(proposal: Widget, chosenIndex: number): Promise<EditResult> {
  const fields = new Set(proposal.editFields ?? []);
  const chosen = proposal.proposedDesigns[chosenIndex];
  const target = proposal.editsWidgetId ? await getOwnedWidgetRow(proposal.userId, proposal.editsWidgetId) : undefined;
  if (!target?.design || target.status !== "active" || !chosen) return { status: "gone" };

  const changesSchedule = fields.has("schedule");
  const data = fields.has("data") ? proposal.data : target.data;
  const design = fields.has("design") ? chosenDesign(chosen, data) : target.design;

  const widget = await commitWidgetEdit(proposal.id, proposal.userId, chosenIndex, target.id, {
    design,
    ...(fields.has("title") && { title: proposal.title }),
    ...(fields.has("subtitle") && { subtitle: proposal.subtitle }),
    ...(fields.has("data") && { data, privateData: target.privateData || proposal.privateData, dataUpdatedAt: new Date(), syncError: null }),
    ...(changesSchedule && {
      refreshBrief: proposal.refreshBrief,
      schedule: proposal.schedule,
      timezone: proposal.timezone,
      privateBrief: target.privateBrief || proposal.privateBrief,
      jobScheduleIds: [],
      lastRunAt: new Date(),
    }),
  });
  if (!widget) return { status: "done" };

  if (changesSchedule) {
    await removeWidgetSchedule(target);
    await registerWidgetSchedule(widget);
  }
  return { status: "applied", widget };
}
