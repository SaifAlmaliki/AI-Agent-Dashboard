import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, LogOut } from "lucide-react";
import { signOutAction } from "@/app/(auth)/actions";
import { Logo } from "@/components/brand/logo";
import { CreateDashboardWizard } from "@/components/dashboard/create-dashboard-wizard";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { Button } from "@/components/ui/button";
import { tryApi } from "@/lib/api/client";
import { getUserDashboard } from "@/lib/dashboards";
import { requireApiAuth, requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Create dashboard" };

export default async function CreateDashboardPage() {
  const loaded = await tryApi(async () => {
    await requireUser();
    // First-time users are onboarding; everyone else is adding another dashboard.
    return Boolean(await getUserDashboard(await requireApiAuth()));
  });
  if (!loaded.ok) return <ServiceUnavailable message={loaded.message} className="min-h-svh content-center" />;
  const hasDashboard = loaded.value;

  return (
    <div className="flex min-h-svh flex-col bg-background bg-dots">
      <header className="flex min-h-16 items-center justify-between gap-4 px-6 py-2">
        <Logo href={hasDashboard ? "/dashboard" : "/"} />
        {hasDashboard ? (
          <Button
            variant="ghost"
            className="h-10 rounded-xl px-4 text-muted-foreground"
            render={<Link href="/dashboard" />}
            nativeButton={false}
          >
            <ArrowLeft />
            Back to dashboard
          </Button>
        ) : (
          <form action={signOutAction}>
            <Button type="submit" variant="ghost" className="h-10 rounded-xl px-4 text-muted-foreground">
              <LogOut />
              Sign out
            </Button>
          </form>
        )}
      </header>
      <main className="flex flex-1 items-start justify-center px-4 pt-6 pb-16 sm:pt-10">
        <CreateDashboardWizard />
      </main>
    </div>
  );
}
