import { and, count, eq, gte, sql } from "drizzle-orm";
import { cache } from "react";
import { agents, aiUsage, db, users, widgets } from "@/db";
import { planFor, type Plan } from "@/lib/plans";
import { formatTokens } from "@/lib/usage/format";

/** The user's plan. Unknown or missing values count as Free. Deduped per request. */
export const getUserPlan = cache(async (userId: string): Promise<Plan> => {
  const [row] = await db.select({ plan: users.plan }).from(users).where(eq(users.id, userId));
  return planFor(row?.plan);
});

/** First instant of the current calendar month in UTC: token allowances reset then. */
export function monthStart(now = new Date()): Date {
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1));
}

export async function countAgents(userId: string): Promise<number> {
  const [{ value }] = await db.select({ value: count() }).from(agents).where(eq(agents.userId, userId));
  return value;
}

export async function countActiveWidgets(userId: string): Promise<number> {
  const [{ value }] = await db
    .select({ value: count() })
    .from(widgets)
    .where(and(eq(widgets.userId, userId), eq(widgets.status, "active")));
  return value;
}

/** Input + output tokens since the start of this month, matching how the Usage page counts. */
export async function tokensThisMonth(userId: string): Promise<number> {
  const [row] = await db
    .select({ total: sql<string>`coalesce(sum(${aiUsage.inputTokens} + ${aiUsage.outputTokens}), 0)` })
    .from(aiUsage)
    .where(and(eq(aiUsage.userId, userId), gte(aiUsage.createdAt, monthStart())));
  return Number(row?.total ?? 0) || 0;
}

export type PlanUsage = {
  plan: Plan;
  agents: number;
  widgets: number;
  tokens: number;
  /** When the token allowance resets (ISO). */
  resetsAt: string;
};

export async function getPlanUsage(userId: string): Promise<PlanUsage> {
  const [plan, agentCount, widgetCount, tokens] = await Promise.all([getUserPlan(userId), countAgents(userId), countActiveWidgets(userId), tokensThisMonth(userId)]);
  const start = monthStart();
  const resetsAt = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 1)).toISOString();
  return { plan, agents: agentCount, widgets: widgetCount, tokens, resetsAt };
}

const upgradeHint = (plan: Plan) => (plan.key === "free" ? " Upgrade to Pro in Settings → Plan for more." : "");

/** A message for the user when they can't create another agent, or null if they can. */
export async function agentLimitError(userId: string): Promise<string | null> {
  const [plan, used] = await Promise.all([getUserPlan(userId), countAgents(userId)]);
  if (used < plan.maxAgents) return null;
  return `Your ${plan.name} plan allows ${plan.maxAgents} agents, and you have ${used}.${upgradeHint(plan)}`;
}

/** A message for the user when they can't add another widget, or null if they can. */
export async function widgetLimitError(userId: string): Promise<string | null> {
  const [plan, used] = await Promise.all([getUserPlan(userId), countActiveWidgets(userId)]);
  if (used < plan.maxWidgets) return null;
  return `Your ${plan.name} plan allows ${plan.maxWidgets} widgets, and you have ${used}. Delete one first.${upgradeHint(plan)}`;
}

/**
 * A message for the user when this month's tokens are used up, or null if there are some left.
 * Checked before each run starts, so the run that crosses the line finishes and the next one is refused.
 */
export async function tokenLimitError(userId: string): Promise<string | null> {
  const [plan, used] = await Promise.all([getUserPlan(userId), tokensThisMonth(userId)]);
  if (used < plan.monthlyTokens) return null;
  return `You've used this month's ${formatTokens(plan.monthlyTokens)} AI tokens on the ${plan.name} plan. They reset on the 1st.${upgradeHint(plan)}`;
}
