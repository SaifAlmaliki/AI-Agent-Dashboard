import { TriangleAlert } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { RETRY_LABEL } from "@/lib/api/messages";
import { cn } from "@/lib/utils";

/**
 * The one "can't reach the service" screen. Layouts and pages render it when `tryApi` says rca-api failed,
 * because a production build hides the message of a thrown server error. The retry link reloads the current URL.
 */
export function ServiceUnavailable({
  message,
  title,
  retryLabel = RETRY_LABEL,
  retryHref = "",
  className,
}: {
  message: string;
  title?: string;
  retryLabel?: string;
  retryHref?: string;
  className?: string;
}) {
  return (
    <div className={cn("mx-auto w-full max-w-2xl p-4 sm:p-6", className)}>
      <Alert variant="destructive">
        <TriangleAlert aria-hidden="true" />
        {title && <AlertTitle>{title}</AlertTitle>}
        <AlertDescription>
          <p>{message}</p>
          {/* A plain anchor: a full reload of the same URL, never a cached client navigation */}
          <a href={retryHref} className={buttonVariants({ variant: "outline", size: "sm", className: "mt-3" })}>
            {retryLabel}
          </a>
        </AlertDescription>
      </Alert>
    </div>
  );
}
