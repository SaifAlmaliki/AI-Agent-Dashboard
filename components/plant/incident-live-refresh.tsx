"use client"

import * as React from "react"
import { useRouter } from "next/navigation"

import { StreamStatus } from "@/components/plant/stream-status"
import { usePlantStream } from "@/components/plant/plant-stream-provider"
import { createIncidentRefresh, incidentPageGate } from "@/lib/rca/live-refresh"
import { streamHealth } from "@/lib/rca/stream"

/**
 * Keeps an incident page current: when the stream reports an update to this incident, or reconnects after a gap, the
 * server render is re-read with `router.refresh()` (at most every 5 s, with a trailing refresh; see `createIncidentRefresh`).
 * Shows whether the live connection is up. Holds still while `incidentPageGate` is paused (the dismiss dialog is open) and
 * catches up once when it is released.
 */
export function IncidentLiveRefresh({ id }: { id: string }) {
  const router = useRouter()
  const stream = usePlantStream()
  const { subscribe } = stream

  React.useEffect(() => {
    const live = createIncidentRefresh(id, () => router.refresh())
    if (incidentPageGate.paused()) live.pause()
    const unsubscribeGate = incidentPageGate.subscribe((paused) => (paused ? live.pause() : live.resume()))
    const unsubscribe = subscribe(live.onMessage)
    return () => {
      unsubscribe()
      unsubscribeGate()
      live.cancel()
    }
  }, [id, router, subscribe])

  return <StreamStatus health={streamHealth(stream)} />
}
