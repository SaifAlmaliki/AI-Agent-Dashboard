import type { Metadata } from "next";
import { AuthForm } from "@/components/auth/auth-form";
import { getSocialUrls } from "@/lib/social-urls";

export const metadata: Metadata = { title: "Sign in" };

export default async function SignInPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;
  return <AuthForm mode="sign-in" initialError={error} {...getSocialUrls()} />;
}
