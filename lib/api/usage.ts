// Server-only: the usage endpoints of rca-api. Import from Server Components and the agent runtime.
import { api, expectOk, type ApiAuth } from "./client.ts";
import type { UsageEntry, UsageSource } from "../usage/meter.ts";
import type { UsageRange } from "../usage/report.ts";

/** Saves one run's usage as the run ends. Failing to save never fails the run. */
export async function recordUsage(auth: ApiAuth, run: { runId: string; agentId: string; source: UsageSource }, entries: UsageEntry[]): Promise<void> {
  if (entries.length === 0) return;
  const result = await api(auth, "post", "/v1/usage", { body: { ...run, entries } });
  if (!result.ok) console.error("Couldn't save AI usage", result.detail);
}

/** The signed-in user's usage for the last `days` days. Throws an ApiError when rca-api can't answer (wrap in `tryApi`). */
export const getUsageReport = async (auth: ApiAuth, days: UsageRange) =>
  expectOk(await api(auth, "get", "/v1/usage/report", { query: { days: String(days) } }));
