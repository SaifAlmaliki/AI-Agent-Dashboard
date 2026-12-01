import { APP_NAME } from "@/components/brand/logo";

/**
 * Client-safe plan definitions: what each plan allows and what the pricing table shows.
 * Enforcement is server-side in lib/plan-limits.ts. Payments happen on TubeGuruji, and a paid
 * user's `users.plan` is set to "pro" there (or by hand) — nothing here takes payment.
 */

export const PRICING_URL = "https://www.tubeguruji.com/#pricing";

export const PLAN_KEYS = ["free", "pro"] as const;
export type PlanKey = (typeof PLAN_KEYS)[number];

export type Plan = {
  key: PlanKey;
  name: string;
  /** Monthly price in USD, shown on the pricing table. */
  price: number;
  tagline: string;
  maxAgents: number;
  /** Active widgets across all of the user's dashboards. */
  maxWidgets: number;
  /** Input + output tokens per calendar month (UTC), counting chats, background tasks, widget updates and schedules. */
  monthlyTokens: number;
  features: string[];
};

/**
 * Token sizing: one agent reply with a couple of tool calls is roughly 15–40K tokens (history + tool results),
 * and a widget update roughly 10–20K. 500K/month is ~20 chats plus a few days of twice-daily widget updates,
 * enough to try the product. 10M/month covers daily use with many widgets on schedules.
 */
export const PLANS: Record<PlanKey, Plan> = {
  free: {
    key: "free",
    name: "Free",
    price: 0,
    tagline: `Try ${APP_NAME} with a couple of agents.`,
    maxAgents: 2,
    maxWidgets: 5,
    monthlyTokens: 500_000,
    features: ["2 AI agents", "5 live widgets", "500K AI tokens / month", "Connected apps & cloud browser", "Scheduled updates"],
  },
  pro: {
    key: "pro",
    name: "Pro",
    price: 19,
    tagline: "For daily dashboards that run themselves.",
    maxAgents: 20,
    maxWidgets: 100,
    monthlyTokens: 10_000_000,
    features: ["20 AI agents", "100 live widgets", "10M AI tokens / month", "Connected apps & cloud browser", "Scheduled tasks & widget updates", "Priority support"],
  },
};

export function isPlanKey(value: unknown): value is PlanKey {
  return typeof value === "string" && (PLAN_KEYS as readonly string[]).includes(value);
}

export function planFor(value: unknown): Plan {
  return PLANS[isPlanKey(value) ? value : "free"];
}
