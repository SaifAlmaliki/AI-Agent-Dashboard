import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { SetupScreen } from "@/components/setup/setup-screen";
import { canRunSetup, isAppConfigured } from "@/lib/setup/status";

export const metadata: Metadata = { title: "Setup" };

// Revisit setup (change keys, switch project) while running `npm run dev` on localhost.
export default async function SetupPage({ searchParams }: { searchParams: Promise<{ setup?: string }> }) {
  if (isAppConfigured() && !(await canRunSetup())) notFound();
  const { setup } = await searchParams;
  return <SetupScreen notice={setup} />;
}
