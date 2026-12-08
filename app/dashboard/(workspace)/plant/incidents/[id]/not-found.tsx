import Link from "next/link";
import { ChevronLeft } from "lucide-react";
import { plantCopy } from "@/lib/rca/copy";
import { INCIDENTS_PATH } from "@/lib/rca/incidents";

const copy = plantCopy.incidents.detail;

/** Shown for an id that isn't a uuid or that the twin doesn't know (`notFound()` in the incident page). */
export default function IncidentNotFound() {
  return (
    <div className="mx-auto w-full max-w-7xl space-y-3 p-4 sm:p-6">
      <Link
        href={INCIDENTS_PATH}
        className="inline-flex min-h-11 items-center gap-1 rounded-md text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring"
      >
        <ChevronLeft aria-hidden="true" className="size-4" />
        {copy.back}
      </Link>
      <h1 className="font-heading text-3xl font-semibold tracking-tight">{copy.notFoundTitle}</h1>
    </div>
  );
}
