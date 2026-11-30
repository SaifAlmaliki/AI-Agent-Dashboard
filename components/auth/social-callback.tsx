"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { completeSocialSignIn } from "@/app/(auth)/actions";

/**
 * CloudHike returns here with `#token=...` or `#error=...` in the URL fragment
 * (fragments never reach the server). Hand the token to a Server Action, which
 * validates it, saves the user, sets the HTTP-only cookie and redirects to /dashboard.
 */
export function SocialCallback() {
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // StrictMode runs effects twice in dev
    started.current = true;

    const params = new URLSearchParams(window.location.hash.slice(1));
    const token = params.get("token");
    const providerError = params.get("error");
    history.replaceState(null, "", window.location.pathname);

    if (!token) {
      setError(providerError ? `Sign in was not completed (${providerError}).` : "Missing sign-in token.");
      return;
    }
    completeSocialSignIn(token).then((res) => {
      if (res?.error) setError(res.error);
    });
  }, []);

  if (error) {
    return (
      <div className="grid gap-3 text-center">
        <p className="text-sm text-destructive">{error}</p>
        <Link href="/sign-in" className="text-sm font-medium underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground">
      <Loader2 className="size-4 animate-spin" />
      Signing you in…
    </div>
  );
}
