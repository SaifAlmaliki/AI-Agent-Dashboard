import { and, count, desc, eq, inArray, lt } from "drizzle-orm";
import { agentSchedules, db, type AgentSchedule } from "@/db";
import type { SchedulePermissions } from "@/lib/schedules/permissions";
import type { ScheduleProposalOutcome, ScheduleRule } from "@/lib/schedules/rule";

type Owner = { userId: string; agentId: string };

const MAX_SCHEDULES_PER_AGENT = 20;
/** Cards nobody answered. They say so once these are gone. */
const PROPOSAL_DAYS = 7;

export async function createScheduleProposal(
  owner: Owner,
  proposal: { title: string; brief: string; rule: ScheduleRule; timezone: string; useBrowser: boolean; isPrivate: boolean; permissions?: SchedulePermissions; widgetId: string | null; replacesScheduleId: string | null },
): Promise<string> {
  const { isPrivate, ...values } = proposal;
  await db.delete(agentSchedules).where(and(eq(agentSchedules.agentId, owner.agentId), eq(agentSchedules.status, "proposed"), lt(agentSchedules.createdAt, new Date(Date.now() - PROPOSAL_DAYS * 86_400_000))));
  const [row] = await db
    .insert(agentSchedules)
    .values({ ...owner, ...values, privateBrief: isPrivate })
    .returning({ id: agentSchedules.id });
  return row.id;
}

/** The owner is part of the query, so a foreign id finds nothing. */
export async function getOwnedSchedule(userId: string, id: string): Promise<AgentSchedule | undefined> {
  const [row] = await db.select().from(agentSchedules).where(and(eq(agentSchedules.id, id), eq(agentSchedules.userId, userId)));
  return row;
}

export async function getScheduleRow(id: string): Promise<AgentSchedule | undefined> {
  const [row] = await db.select().from(agentSchedules).where(eq(agentSchedules.id, id));
  return row;
}

/** Confirmed schedules, including paused and finished ones, newest first. */
export async function listConfirmedSchedules(userId: string, agentId: string): Promise<AgentSchedule[]> {
  return db
    .select()
    .from(agentSchedules)
    .where(and(eq(agentSchedules.userId, userId), eq(agentSchedules.agentId, agentId), inArray(agentSchedules.status, ["active", "finished"])))
    .orderBy(desc(agentSchedules.createdAt));
}

export async function listActiveSchedules(userId: string, agentId: string): Promise<AgentSchedule[]> {
  return db
    .select()
    .from(agentSchedules)
    .where(and(eq(agentSchedules.userId, userId), eq(agentSchedules.agentId, agentId), eq(agentSchedules.status, "active")))
    .orderBy(desc(agentSchedules.createdAt));
}

export async function hasRoomForSchedule({ userId, agentId }: Owner): Promise<boolean> {
  const [{ value }] = await db
    .select({ value: count() })
    .from(agentSchedules)
    .where(and(eq(agentSchedules.userId, userId), eq(agentSchedules.agentId, agentId), eq(agentSchedules.status, "active")));
  return value < MAX_SCHEDULES_PER_AGENT;
}

/** How each schedule card in the chat ended. Without one, the user can still answer it. */
export async function getScheduleOutcomes(ids: string[], userId: string): Promise<Map<string, ScheduleProposalOutcome>> {
  if (ids.length === 0) return new Map();
  const rows = await db
    .select({ id: agentSchedules.id, status: agentSchedules.status })
    .from(agentSchedules)
    .where(and(inArray(agentSchedules.id, ids), eq(agentSchedules.userId, userId)));
  const found = new Map(rows.map((row) => [row.id, row.status]));
  const outcomes = new Map<string, ScheduleProposalOutcome>();
  for (const id of ids) {
    const status = found.get(id);
    if (!status) outcomes.set(id, { status: "gone" });
    else if (status === "declined") outcomes.set(id, { status: "declined" });
    else if (status !== "proposed") outcomes.set(id, { status: "confirmed" });
  }
  return outcomes;
}
