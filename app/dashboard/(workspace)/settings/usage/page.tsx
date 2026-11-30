import type { Metadata } from "next";
import { UsageView } from "@/components/settings/usage-view";
import { requireUser } from "@/lib/session";
import { getUsageReport, parseUsageRange } from "@/lib/usage/store";

export const metadata: Metadata = { title: "Usage · Settings" };

type Props = { searchParams: Promise<{ range?: string }> };

export default async function UsagePage({ searchParams }: Props) {
  const [user, { range }] = await Promise.all([requireUser(), searchParams]);
  const days = parseUsageRange(range);
  const report = await getUsageReport(user.id, days);
  return <UsageView report={report} />;
}
