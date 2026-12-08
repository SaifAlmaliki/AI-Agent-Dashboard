"use client"

import * as React from "react"
import { TriangleAlert } from "lucide-react"

import { usePlantMeta } from "@/components/plant/plant-meta-provider"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { plantCopy } from "@/lib/rca/copy"
import { isDetectionPaused } from "@/lib/rca/incidents"

/**
 * Warns when rca-detect has not sent a heartbeat for 5 minutes, so an empty incident list isn't mistaken for a quiet plant.
 * `detect_last_seen` is rca-api's wall clock, hence `Date.now()` and not the source clock. The first render (server and
 * hydration) judges by the server's render time, so the HTML always matches; after mount it uses the browser's clock and
 * is re-judged with every meta poll. Needs a `PlantMetaProvider` above it.
 * `incidentsFailed` adds the "Couldn't load incidents." notice for a page whose incident request failed.
 */
export function DetectionNotice({ incidentsFailed = false }: { incidentsFailed?: boolean }) {
  const { meta, renderedAt } = usePlantMeta()
  const [wallNow, setWallNow] = React.useState(renderedAt)
  React.useEffect(() => setWallNow(Date.now()), [meta])

  const paused = isDetectionPaused(meta.detect_last_seen, wallNow)
  if (!paused && !incidentsFailed) return null

  return (
    <div className="space-y-3">
      {incidentsFailed ? <NoticeAlert>{plantCopy.incidents.loadError}</NoticeAlert> : null}
      {paused ? <NoticeAlert>{plantCopy.detection.paused}</NoticeAlert> : null}
    </div>
  )
}

function NoticeAlert({ children }: { children: React.ReactNode }) {
  return (
    <Alert variant="destructive">
      <TriangleAlert aria-hidden="true" />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  )
}
