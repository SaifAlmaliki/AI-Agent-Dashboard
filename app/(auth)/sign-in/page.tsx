import type { Metadata } from "next";
import { AuthForm } from "@/components/auth/auth-form";
import { nullOnApiError } from "@/lib/api/client";
import { getSetupStatus } from "@/lib/api/users";

export const metadata: Metadata = { title: "Sign in" };

export default async function SignInPage() {
  // With rca-api down the form still renders; signing in then says why it can't proceed.
  const status = await nullOnApiError(getSetupStatus);
  return <AuthForm noAccountsYet={status !== null && !status.hasAdmin} />;
}
