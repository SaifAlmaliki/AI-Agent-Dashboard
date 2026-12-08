import { ServiceUnavailable } from "@/components/service-unavailable"
import { plantCopy } from "@/lib/rca/copy"

/** Shown instead of a page when rca-api can't be reached, answers an error, or refuses our token. */
export function PlantUnavailable({ retryHref = "/dashboard/plant" }: { retryHref?: string }) {
  const copy = plantCopy.unavailable
  return <ServiceUnavailable title={copy.title} message={copy.message} retryLabel={copy.retry} retryHref={retryHref} />
}
