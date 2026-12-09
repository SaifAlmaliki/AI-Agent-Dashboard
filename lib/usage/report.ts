import type { components } from "../api/types.ts";

export const USAGE_RANGES = [7, 30, 90] as const;
export type UsageRange = (typeof USAGE_RANGES)[number];

export function parseUsageRange(value: unknown): UsageRange {
  const days = Number(value);
  return (USAGE_RANGES as readonly number[]).includes(days) ? (days as UsageRange) : 30;
}

/** Everything the Usage page shows for the last `days` days (UTC), as rca-api builds it. */
export type UsageReport = components["schemas"]["UsageReport"];
