import type { Metadata } from "next";
import { PlanView } from "@/components/settings/plan-view";
import { getPlanUsage } from "@/lib/plan-limits";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Plan & pricing · Settings" };

export default async function PlanPage() {
  const user = await requireUser();
  const usage = await getPlanUsage(user.id);
  return <PlanView usage={usage} />;
}
