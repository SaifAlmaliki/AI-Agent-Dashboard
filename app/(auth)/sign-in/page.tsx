import type { Metadata } from "next";
import { AuthForm } from "@/components/auth/auth-form";
import { countUsers } from "@/lib/auth/users";

export const metadata: Metadata = { title: "Sign in" };

export default async function SignInPage() {
  return <AuthForm noAccountsYet={(await countUsers()) === 0} />;
}
