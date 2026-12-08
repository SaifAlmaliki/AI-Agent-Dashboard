import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { AuthShowcase } from "@/components/auth/auth-showcase";
import { ChangePasswordForm } from "@/components/auth/change-password-form";
import { Logo } from "@/components/brand/logo";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { tryApi } from "@/lib/api/client";
import { getSessionAllowingPasswordChange } from "@/lib/session";
import { isAppConfigured } from "@/lib/setup/status";

export const metadata: Metadata = { title: "Change password" };

// Reads the session and the database per request, so it can't be prerendered at build time.
export const dynamic = "force-dynamic";

export default async function ChangePasswordPage() {
  if (!isAppConfigured()) redirect("/");
  const result = await tryApi(getSessionAllowingPasswordChange);
  if (!result.ok) return <ServiceUnavailable message={result.message} className="min-h-svh content-center" />;
  const session = result.value;
  if (!session) redirect("/sign-in");
  const forced = session.user.mustChangePassword;

  return (
    <main className="grid min-h-svh bg-background lg:grid-cols-[1fr_1.05fr]">
      <div className="relative flex flex-col px-6 py-8 sm:px-12">
        <Logo />
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[400px]">
            <div className="mb-8">
              <h1 className="text-3xl font-bold">Choose a new password</h1>
              <p className="mt-2 text-muted-foreground">
                {forced
                  ? "Your administrator set a temporary password. Pick your own to continue."
                  : "Pick a new password for your account."}
              </p>
            </div>
            <div className="grid gap-6">
              <ChangePasswordForm from={forced ? "forced" : "settings"} />
              {!forced && (
                <p className="text-center text-sm text-muted-foreground">
                  <Link href="/dashboard" className="font-medium text-primary hover:underline">
                    Back to dashboard
                  </Link>
                </p>
              )}
            </div>
          </div>
        </div>
        <p className="text-center text-xs text-muted-foreground lg:text-left">
          By continuing you agree to our Terms and Privacy Policy.
        </p>
      </div>

      <AuthShowcase />
    </main>
  );
}
