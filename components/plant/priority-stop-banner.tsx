"use client"

import Link from "next/link"
import { OctagonAlert } from "lucide-react"

import { NoticeAlert } from "@/components/plant/detection-notice"
import { usePlantMeta } from "@/components/plant/plant-meta-provider"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { buttonVariants } from "@/components/ui/button"
import { useIncidentList } from "@/hooks/use-incident-list"
import { usePlantStream } from "@/components/plant/plant-stream-provider"
import { useSourceNow } from "@/hooks/use-source-now"
import { incidentLinkPrefix, plantCopy, stackerLabel, stopSummary } from "@/lib/rca/copy"
import {
  bannerIncidents,
  formatDuration,
  incidentHref,
  OPEN_INCIDENTS_QUERY,
  showIncidentsLoadError,
  type Incident,
} from "@/lib/rca/incidents"

/**
 * One alert per stop that is still running. Starts from the server's open incidents, follows `incident` frames on the
 * stream and re-reads the list after every stream gap (see `useIncidentList`), so a banner appears when a stop reaches
 * 30 s and goes when it ends or is dismissed. The duration is measured on the source clock (the page's shared meta poll)
 * and re-rendered every 5 s. Needs a `PlantMetaProvider` above it.
 *
 * Only the title is the live alert: the duration changes every few seconds and mustn't be announced each time.
 *
 * It is always mounted. When the server's incident read failed (`initialFailed`, `initial` is `[]`) it shows "Couldn't load
 * incidents." until the first re-read through the BFF works, so the banner heals itself instead of staying blind.
 */
export function PriorityStopBanner({ initial, initialFailed = false }: { initial: Incident[]; initialFailed?: boolean }) {
  const { meta } = usePlantMeta()
  const stream = usePlantStream()
  const now = useSourceNow(meta.now, stream.states.values(), meta.sourceMode)
  const { incidents, loaded } = useIncidentList(initial, OPEN_INCIDENTS_QUERY, stream.subscribe, now)

  const running = bannerIncidents(incidents)
  const failed = showIncidentsLoadError(initialFailed, loaded)
  if (running.length === 0 && !failed) return null

  return (
    <div className="space-y-3">
      {failed ? <NoticeAlert>{plantCopy.incidents.loadError}</NoticeAlert> : null}
      {running.map((incident) => (
        <Alert key={incident.id} variant="destructive" role="group">
          <OctagonAlert aria-hidden="true" />
          <AlertTitle role="alert" className="font-semibold tracking-wide">
            {plantCopy.banner.title}
            <span className="sr-only">. {stackerLabel(incident.stacker)}</span>
          </AlertTitle>
          <AlertDescription className="[&_a]:no-underline">
            <p className="font-medium tabular-nums">
              {stopSummary(incident.stacker, formatDuration((now - Date.parse(incident.startedAt)) / 1000), incident.manual)}
            </p>
            <p>{incident.title}</p>
            <Link
              href={incidentHref(incident.id)}
              className={buttonVariants({ variant: "outline", size: "sm", className: "mt-3 min-h-11" })}
            >
              <span className="sr-only">{incidentLinkPrefix(incident.stacker)}</span>
              {plantCopy.banner.investigate}
            </Link>
          </AlertDescription>
        </Alert>
      ))}
    </div>
  )
}
