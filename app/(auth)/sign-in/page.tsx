import type { Metadata } from "next";
import { AuthForm } from "@/components/auth/auth-form";
import { countUsers } from "@/lib/auth/users";

export const metadata: Metadata = { title: "Sign in" };

export default async function SignInPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;
  return <AuthForm noAccountsYet={(await countUsers()) === 0} initialError={error} />;
}
