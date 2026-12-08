"use client";

import { Button } from "@/components/ui/button";
import { GENERIC_DETAIL, RETRY_LABEL, UNREACHABLE_DETAIL, UNREACHABLE_MESSAGE } from "@/lib/api/messages";

/**
 * What any page shows when it throws. An `ApiError` for an unreachable rca-api names the service; in a
 * production build Next hides the message of server errors, so there it falls back to the generic text.
 */
export default function RouteError({ error, retry }: { error: unknown; retry: () => void }) {
  const unreachable = error instanceof Error && error.message === UNREACHABLE_DETAIL;
  return (
    <main className="grid min-h-svh place-items-center px-6">
      <div role="alert" className="grid max-w-sm gap-4 text-center">
        <p className="text-sm text-muted-foreground">{unreachable ? UNREACHABLE_MESSAGE : GENERIC_DETAIL}</p>
        <Button onClick={() => retry()} className="mx-auto">
          {RETRY_LABEL}
        </Button>
      </div>
    </main>
  );
}
