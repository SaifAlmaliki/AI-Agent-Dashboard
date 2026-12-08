import { redirect } from "next/navigation";
import { AuthShowcase } from "@/components/auth/auth-showcase";
import { Logo } from "@/components/brand/logo";
import { ApiError } from "@/lib/api/client";
import { getSessionAllowingPasswordChange } from "@/lib/session";
import { isAppConfigured } from "@/lib/setup/status";

// These pages read the session and the database per request. Prerendering them at build
// time would query the database, which is not available on the build machine.
export const dynamic = "force-dynamic";

export default async function AuthLayout({ children }: { children: React.ReactNode }) {
  if (!isAppConfigured()) redirect("/");
  // Already signed in - straight to the dashboard. With rca-api down the session can't be checked: show
  // the form, so that signing in says why it can't proceed.
  const session = await getSessionAllowingPasswordChange().catch((error) => {
    if (error instanceof ApiError) return null;
    throw error;
  });
  if (session) redirect(session.user.mustChangePassword ? "/change-password" : "/dashboard");

  return (
    <main className="grid min-h-svh bg-background lg:grid-cols-[1fr_1.05fr]">
      {/* Form column */}
      <div className="relative flex flex-col px-6 py-8 sm:px-12">
        <Logo />
        <div className="flex flex-1 items-center justify-center py-10">{children}</div>
        <p className="text-center text-xs text-muted-foreground lg:text-left">
          By continuing you agree to our Terms and Privacy Policy.
        </p>
      </div>

      <AuthShowcase />
    </main>
  );
}
