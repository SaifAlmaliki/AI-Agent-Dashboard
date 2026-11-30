import type { Metadata } from "next";
import { SocialCallback } from "@/components/auth/social-callback";

export const metadata: Metadata = { title: "Signing you in…" };

export default function AuthCallbackPage() {
  return (
    <main className="flex min-h-svh items-center justify-center bg-background bg-dots p-6">
      <SocialCallback />
    </main>
  );
}
