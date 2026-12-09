import { and, count, desc, eq, inArray, lt } from "drizzle-orm";
import { agentTasks, db, widgets, type Widget } from "@/db";
import type { ScheduleRule } from "@/lib/schedules/rule";
import { readWidgetAppearance } from "@/lib/widgets/appearance";
import { readBox } from "@/lib/widgets/layout";
import type { WidgetData, WidgetDesign, WidgetEditField, WidgetRecord } from "@/lib/widgets/spec";

type Owner = { userId: string; agentId: string };

const ACTIVE_TASKS = ["queued", "running"];
const MAX_WIDGETS_PER_AGENT = 24;
/** Designs nobody picked. Their cards say so once these are gone. */
const PROPOSAL_DAYS = 7;

async function refreshingIds(ids: string[]): Promise<Set<string>> {
  if (ids.length === 0) return new Set();
  const rows = await db
    .select({ widgetId: agentTasks.widgetId })
    .from(agentTasks)
    .where(and(inArray(agentTasks.widgetId, ids), inArray(agentTasks.status, ACTIVE_TASKS)));
  return new Set(rows.flatMap((row) => (row.widgetId ? [row.widgetId] : [])));
}

function toRecord(row: Widget, refreshing: Set<string>): WidgetRecord {
  return {
    id: row.id,
    agentId: row.agentId,
    title: row.title,
    subtitle: row.subtitle,
    design: row.design!,
    data: row.data,
    size: row.size,
    layout: readBox(row.layout),
    appearance: readWidgetAppearance(row.appearance),
    locked: row.locked,
    schedule: row.refreshBrief ? row.schedule : null,
    scheduleEnabled: row.scheduleEnabled,
    timezone: row.timezone,
    dataUpdatedAt: row.dataUpdatedAt.toISOString(),
    syncError: row.syncError,
    refreshing: refreshing.has(row.id),
  };
}

/** The user's live widgets, newest first, on one dashboard or from one agent. The owner is part of the query, so a foreign id finds nothing. */
export async function listWidgetRows(userId: string, scope: { agentId?: string; dashboardId?: string }): Promise<Widget[]> {
  return db
    .select()
    .from(widgets)
    .where(
      and(
        eq(widgets.userId, userId),
        eq(widgets.status, "active"),
        scope.agentId ? eq(widgets.agentId, scope.agentId) : undefined,
        scope.dashboardId ? eq(widgets.dashboardId, scope.dashboardId) : undefined,
      ),
    )
    .orderBy(desc(widgets.createdAt));
}

export async function toWidgetRecords(rows: Widget[]): Promise<WidgetRecord[]> {
  const refreshing = await refreshingIds(rows.map((row) => row.id));
  return rows.map((row) => toRecord(row, refreshing));
}

export async function getWidgetRow(id: string): Promise<Widget | undefined> {
  const [row] = await db.select().from(widgets).where(eq(widgets.id, id));
  return row;
}

export async function getOwnedWidgetRow(userId: string, id: string): Promise<Widget | undefined> {
  const [row] = await db.select().from(widgets).where(and(eq(widgets.id, id), eq(widgets.userId, userId)));
  return row;
}

export async function hasRoomForWidget({ userId, agentId }: Owner): Promise<boolean> {
  const [{ value }] = await db
    .select({ value: count() })
    .from(widgets)
    .where(and(eq(widgets.userId, userId), eq(widgets.agentId, agentId), eq(widgets.status, "active")));
  return value < MAX_WIDGETS_PER_AGENT;
}

export async function createWidgetProposal(
  owner: Owner,
  proposal: {
    title: string;
    subtitle: string | null;
    data: WidgetData;
    designs: WidgetDesign[];
    schedule: ScheduleRule | null;
    refreshBrief: string | null;
    timezone: string;
    isPrivate: boolean;
    edit?: { widgetId: string; fields: WidgetEditField[] };
  },
): Promise<string> {
  const { title, subtitle, data, designs, schedule, refreshBrief, timezone, isPrivate, edit } = proposal;
  await db
    .delete(widgets)
    .where(and(eq(widgets.agentId, owner.agentId), eq(widgets.status, "proposed"), lt(widgets.createdAt, new Date(Date.now() - PROPOSAL_DAYS * 86_400_000))));
  const [row] = await db
    .insert(widgets)
    .values({ ...owner, title, subtitle, data, proposedDesigns: designs, schedule, refreshBrief, timezone, privateBrief: isPrivate, privateData: isPrivate, editsWidgetId: edit?.widgetId, editFields: edit?.fields })
    .returning({ id: widgets.id });
  return row.id;
}

/** Turns a proposal into a live widget at Medium. Undefined means it was already picked, so only the first pick counts. */
export async function activateWidget(id: string, userId: string, values: { dashboardId: string; chosenDesign: number; design: WidgetDesign }): Promise<Widget | undefined> {
  const [row] = await db
    .update(widgets)
    .set({ ...values, status: "active", size: "medium", dataUpdatedAt: new Date(), lastRunAt: new Date() })
    .where(and(eq(widgets.id, id), eq(widgets.userId, userId), eq(widgets.status, "proposed")))
    .returning();
  return row;
}

/** Applies an edit the user accepted, all or nothing. Undefined means it was already applied, so only the first press counts. */
export async function commitWidgetEdit(proposalId: string, userId: string, chosenDesign: number, widgetId: string, values: Partial<typeof widgets.$inferInsert>): Promise<Widget | undefined> {
  return db.transaction(async (tx) => {
    const [claimed] = await tx
      .update(widgets)
      .set({ status: "applied", chosenDesign })
      .where(and(eq(widgets.id, proposalId), eq(widgets.userId, userId), eq(widgets.status, "proposed")))
      .returning({ id: widgets.id });
    if (!claimed) return undefined;
    const [row] = await tx
      .update(widgets)
      .set(values)
      .where(and(eq(widgets.id, widgetId), eq(widgets.userId, userId), eq(widgets.status, "active")))
      .returning();
    return row;
  });
}

/** Puts new data on a widget. The design stays exactly as the user picked it. `append` adds to a chart's history instead of replacing it. */
export async function writeWidgetData(id: string, data: WidgetData, { isPrivate, appendSeries }: { isPrivate: boolean; appendSeries: boolean }) {
  const current = await getWidgetRow(id);
  if (!current) return;
  let series = data.series;
  if (appendSeries && series && current.data.series) {
    const labels = new Set(series.points.map((point) => point.label));
    series = { ...series, points: [...current.data.series.points.filter((point) => !labels.has(point.label)), ...series.points].slice(-60) };
  }
  await db
    .update(widgets)
    .set({ data: { ...data, series }, privateData: isPrivate, dataUpdatedAt: new Date(), syncError: null })
    .where(eq(widgets.id, id));
}

