"use client"

import type * as React from "react"
import { TriangleAlert } from "lucide-react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { usePolledJson } from "@/hooks/use-polled-json"
import type { components } from "@/lib/rca/api-types"
import { plantCopy } from "@/lib/rca/copy"
import { isDetectionPaused } from "@/lib/rca/incidents"

type Meta = components["schemas"]["Meta"]

/**
 * Warns when rca-detect has not sent a heartbeat for 5 minutes, so an empty incident list isn't mistaken for a quiet plant.
 * `detect_last_seen` is rca-api's wall clock, hence `Date.now()` and not the source clock. Re-read every 30 s.
 * `incidentsFailed` adds the "Couldn't load incidents." notice for a page whose incident request failed.
 */
export function DetectionNotice({
  initialMeta,
  incidentsFailed = false,
}: {
  initialMeta: Pick<Meta, "detect_last_seen">
  incidentsFailed?: boolean
}) {
  const meta = usePolledJson<Pick<Meta, "detect_last_seen">>("/api/rca/meta", initialMeta)
  const paused = isDetectionPaused(meta.detect_last_seen, Date.now())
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
