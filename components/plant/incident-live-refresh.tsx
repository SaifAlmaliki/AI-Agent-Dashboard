"use client"

import * as React from "react"
import { useRouter } from "next/navigation"

import { StreamStatus } from "@/components/plant/stream-status"
import { useRcaStream } from "@/hooks/use-rca-stream"
import { createIncidentRefresh } from "@/lib/rca/live-refresh"
import { streamHealth } from "@/lib/rca/stream"

/**
 * Keeps an incident page current: when the stream reports an update to this incident, or reconnects after a gap, the
 * server render is re-read with `router.refresh()` (at most every 5 s, with a trailing refresh; see `createIncidentRefresh`).
 * Shows whether the live connection is up.
 */
export function IncidentLiveRefresh({ id }: { id: string }) {
  const router = useRouter()
  const stream = useRcaStream({ assets: [] })
  const { subscribe } = stream

  React.useEffect(() => {
    const live = createIncidentRefresh(id, () => router.refresh())
    const unsubscribe = subscribe(live.onMessage)
    return () => {
      unsubscribe()
      live.cancel()
    }
  }, [id, router, subscribe])

  return <StreamStatus health={streamHealth(stream)} />
}
