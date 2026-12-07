import Link from "next/link"
import { TriangleAlert } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { buttonVariants } from "@/components/ui/button"
import { plantCopy } from "@/lib/rca/copy"

/** Shown instead of a page when rca-api can't be reached, answers an error, or refuses our token. */
export function PlantUnavailable({ retryHref = "/dashboard/plant" }: { retryHref?: string }) {
  return (
    <div className="mx-auto w-full max-w-2xl p-4 sm:p-6">
      <Alert variant="destructive">
        <TriangleAlert aria-hidden="true" />
        <AlertTitle>{plantCopy.unavailable.title}</AlertTitle>
        <AlertDescription>
          <p>{plantCopy.unavailable.message}</p>
          <Link href={retryHref} className={buttonVariants({ variant: "outline", size: "sm", className: "mt-3" })}>
            {plantCopy.unavailable.retry}
          </Link>
        </AlertDescription>
      </Alert>
    </div>
  )
}
