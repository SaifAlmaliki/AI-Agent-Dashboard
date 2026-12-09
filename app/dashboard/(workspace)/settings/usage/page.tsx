import type { Metadata } from "next";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { UsageView } from "@/components/settings/usage-view";
import { tryApi } from "@/lib/api/client";
import { getUsageReport } from "@/lib/api/usage";
import { requireApiAuth } from "@/lib/session";
import { parseUsageRange } from "@/lib/usage/report";

export const metadata: Metadata = { title: "Usage · Settings" };

type Props = { searchParams: Promise<{ range?: string }> };

export default async function UsagePage({ searchParams }: Props) {
  const [auth, { range }] = await Promise.all([requireApiAuth(), searchParams]);
  const days = parseUsageRange(range);
  const loaded = await tryApi(() => getUsageReport(auth, days));
  if (!loaded.ok) return <ServiceUnavailable message={loaded.message} />;
  return <UsageView report={loaded.value} />;
}
