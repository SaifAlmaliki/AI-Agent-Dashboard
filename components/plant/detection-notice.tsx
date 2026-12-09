"use client"

import * as React from "react"
import { TriangleAlert } from "lucide-react"

import { usePlantMeta } from "@/components/plant/plant-meta-provider"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { plantCopy } from "@/lib/rca/copy"
import { isDetectionPaused } from "@/lib/rca/incidents"

/**
 * Warns when rca-detect has not sent a heartbeat for 5 minutes, so an empty incident list isn't mistaken for a quiet plant.
 * `detectLastSeen` and `serverNow` are both rca-api's wall clock, taken from the same `/v1/meta` answer, so the browser's
 * own clock plays no part and the server render and hydration agree. Re-judged with every meta poll. Needs a
 * `PlantMetaProvider` above it.
 */
export function DetectionNotice() {
  const { meta } = usePlantMeta()
  const paused = isDetectionPaused(meta.detectLastSeen, meta.serverNow)
  return paused ? <NoticeAlert>{plantCopy.detection.paused}</NoticeAlert> : null
}

/** A destructive notice above a plant page's content (detection paused, incidents couldn't be loaded). */
export function NoticeAlert({ children }: { children: React.ReactNode }) {
  return (
    <Alert variant="destructive">
      <TriangleAlert aria-hidden="true" />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  )
}
