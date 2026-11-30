import { and, count, countDistinct, desc, eq, gte, sql, sum } from "drizzle-orm";
import { agentMessages, agentSchedules, agents, agentTasks, aiUsage, db, widgets } from "@/db";
import type { UsageEntry, UsageSource } from "@/lib/usage/meter";

/** Saves one run's usage. Failing to save never fails the run. */
export async function recordUsage(
  run: { runId: string; userId: string; agentId: string; source: UsageSource },
  entries: UsageEntry[],
): Promise<void> {
  if (entries.length === 0) return;
  try {
    await db.insert(aiUsage).values(entries.map((entry) => ({ ...run, ...entry })));
  } catch (err) {
    console.error("Couldn't save AI usage", err instanceof Error ? err.message : "unknown error");
  }
}

export const USAGE_RANGES = [7, 30, 90] as const;
export type UsageRange = (typeof USAGE_RANGES)[number];

export function parseUsageRange(value: unknown): UsageRange {
  const days = Number(value);
  return (USAGE_RANGES as readonly number[]).includes(days) ? (days as UsageRange) : 30;
}

type TokenTotals = { inputTokens: number; outputTokens: number; totalTokens: number; requests: number };

export type UsageReport = {
  days: UsageRange;
  /** First day in the range, YYYY-MM-DD in UTC. */
  from: string;
  totals: TokenTotals & { cachedTokens: number; reasoningTokens: number; runs: number };
  /** One entry per UTC day, oldest first, with no gaps. */
  daily: { date: string; tokens: number }[];
  byAgent: { agentId: string | null; name: string; totalTokens: number; runs: number }[];
  byModel: (TokenTotals & { model: string })[];
  bySource: { source: string; totalTokens: number; runs: number }[];
  byKind: { kind: string; totalTokens: number; requests: number }[];
  activity: { messagesSent: number; backgroundRuns: number; failedRuns: number; agents: number; activeWidgets: number; activeSchedules: number };
};

const n = (value: unknown) => Number(value ?? 0) || 0;
const dayKey = (date: Date) => date.toISOString().slice(0, 10);

/** Everything the Usage page shows for the last `days` days (UTC). */
export async function getUsageReport(userId: string, days: UsageRange): Promise<UsageReport> {
  const start = new Date();
  start.setUTCHours(0, 0, 0, 0);
  start.setUTCDate(start.getUTCDate() - (days - 1));

  const inRange = and(eq(aiUsage.userId, userId), gte(aiUsage.createdAt, start));
  const totalTokens = sql<number>`coalesce(sum(${aiUsage.inputTokens} + ${aiUsage.outputTokens}), 0)`;
  const day = sql<string>`to_char(${aiUsage.createdAt} at time zone 'UTC', 'YYYY-MM-DD')`;

  const [[totals], dailyRows, agentRows, modelRows, sourceRows, kindRows, activity] = await Promise.all([
    db
      .select({
        inputTokens: sum(aiUsage.inputTokens),
        outputTokens: sum(aiUsage.outputTokens),
        cachedTokens: sum(aiUsage.cachedTokens),
        reasoningTokens: sum(aiUsage.reasoningTokens),
        requests: sum(aiUsage.requests),
        runs: countDistinct(aiUsage.runId),
      })
      .from(aiUsage)
      .where(inRange),
    db
      .select({ day, totalTokens })
      .from(aiUsage)
      .where(inRange)
      .groupBy(day),
    db
      .select({ agentId: aiUsage.agentId, name: agents.name, totalTokens, runs: countDistinct(aiUsage.runId) })
      .from(aiUsage)
      .leftJoin(agents, eq(agents.id, aiUsage.agentId))
      .where(inRange)
      .groupBy(aiUsage.agentId, agents.name)
      .orderBy(desc(totalTokens)),
    db
      .select({
        model: aiUsage.model,
        inputTokens: sum(aiUsage.inputTokens),
        outputTokens: sum(aiUsage.outputTokens),
        requests: sum(aiUsage.requests),
        totalTokens,
      })
      .from(aiUsage)
      .where(inRange)
      .groupBy(aiUsage.model)
      .orderBy(desc(totalTokens)),
    db
      .select({ source: aiUsage.source, totalTokens, runs: countDistinct(aiUsage.runId) })
      .from(aiUsage)
      .where(inRange)
      .groupBy(aiUsage.source)
      .orderBy(desc(totalTokens)),
    db
      .select({ kind: aiUsage.kind, totalTokens, requests: sum(aiUsage.requests) })
      .from(aiUsage)
      .where(inRange)
      .groupBy(aiUsage.kind)
      .orderBy(desc(totalTokens)),
    getActivity(userId, start),
  ]);

  const byDay = new Map(dailyRows.map((row) => [row.day, n(row.totalTokens)]));
  const daily = Array.from({ length: days }, (_, i) => {
    const date = new Date(start);
    date.setUTCDate(start.getUTCDate() + i);
    const key = dayKey(date);
    return { date: key, tokens: byDay.get(key) ?? 0 };
  });

  const inputTokens = n(totals?.inputTokens);
  const outputTokens = n(totals?.outputTokens);

  return {
    days,
    from: dayKey(start),
    totals: {
      inputTokens,
      outputTokens,
      totalTokens: inputTokens + outputTokens,
      cachedTokens: n(totals?.cachedTokens),
      reasoningTokens: n(totals?.reasoningTokens),
      requests: n(totals?.requests),
      runs: n(totals?.runs),
    },
    daily,
    byAgent: agentRows.map((row) => ({ agentId: row.agentId, name: row.name ?? "Deleted agent", totalTokens: n(row.totalTokens), runs: n(row.runs) })),
    byModel: modelRows.map((row) => ({
      model: row.model,
      inputTokens: n(row.inputTokens),
      outputTokens: n(row.outputTokens),
      totalTokens: n(row.totalTokens),
      requests: n(row.requests),
    })),
    bySource: sourceRows.map((row) => ({ source: row.source, totalTokens: n(row.totalTokens), runs: n(row.runs) })),
    byKind: kindRows.map((row) => ({ kind: row.kind, totalTokens: n(row.totalTokens), requests: n(row.requests) })),
    activity,
  };
}

async function getActivity(userId: string, start: Date): Promise<UsageReport["activity"]> {
  const [[messages], [tasks], [agentCount], [widgetCount], [scheduleCount]] = await Promise.all([
    db
      .select({ value: count() })
      .from(agentMessages)
      .where(and(eq(agentMessages.userId, userId), eq(agentMessages.role, "user"), gte(agentMessages.createdAt, start))),
    db
      .select({ value: count(), failed: sql<number>`count(*) filter (where ${agentTasks.status} = 'failed')` })
      .from(agentTasks)
      .where(and(eq(agentTasks.userId, userId), gte(agentTasks.createdAt, start))),
    db.select({ value: count() }).from(agents).where(eq(agents.userId, userId)),
    db
      .select({ value: count() })
      .from(widgets)
      .where(and(eq(widgets.userId, userId), eq(widgets.status, "active"))),
    db
      .select({ value: count() })
      .from(agentSchedules)
      .where(and(eq(agentSchedules.userId, userId), eq(agentSchedules.status, "active"), eq(agentSchedules.enabled, true))),
  ]);
  return {
    messagesSent: n(messages?.value),
    backgroundRuns: n(tasks?.value),
    failedRuns: n(tasks?.failed),
    agents: n(agentCount?.value),
    activeWidgets: n(widgetCount?.value),
    activeSchedules: n(scheduleCount?.value),
  };
}
