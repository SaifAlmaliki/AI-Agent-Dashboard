"use client";

import { useEffect } from "react";
import { CheckCircle2, CircleX } from "lucide-react";

export function AppConnectedNotice({ failed }: { failed: boolean }) {
  useEffect(() => {
    if (failed) return;
    // Browsers only allow this for windows a script opened, so the text below covers the other cases.
    const timer = setTimeout(() => window.close(), 800);
    return () => clearTimeout(timer);
  }, [failed]);

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-background p-6 text-center">
      {failed ? <CircleX aria-hidden className="size-10 text-destructive" /> : <CheckCircle2 aria-hidden className="size-10 text-primary" />}
      <h1 className="mt-4 text-lg font-semibold">{failed ? "That didn't connect" : "You're connected"}</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        {failed ? "Close this window and try again from the app." : "You can close this window and go back to the app."}
      </p>
    </main>
  );
}
