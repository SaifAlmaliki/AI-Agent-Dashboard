"use client"

import * as React from "react"

import { openIncidentsUrl, reconcileIncidents, upsertIncident, type Incident } from "@/lib/rca/incidents"
import type { RcaStream } from "@/hooks/use-rca-stream"

/**
 * The open incidents, from the server render and then from the stream's `incident` frames. Frames are only deltas, so
 * after any gap (the first connection, a reconnect, a `lagged` reconnect, a tab that was hidden for a minute) the
 * socket's `hello` triggers a re-read of the list through the BFF and the answer replaces what is on screen. A failed
 * re-read keeps the old list; an older answer never overwrites a newer one; frames that arrive during the re-read are
 * applied on top of it.
 */
export function useOpenIncidents(initial: Incident[], subscribe: RcaStream["subscribe"]): Incident[] {
  const [incidents, setIncidents] = React.useState(initial)

  React.useEffect(() => {
    let controller: AbortController | null = null
    let frames: Incident[] = []

    const reread = async () => {
      controller?.abort()
      const mine = new AbortController()
      controller = mine
      frames = []
      try {
        const res = await fetch(openIncidentsUrl(), { cache: "no-store", signal: mine.signal })
        if (!res.ok) return
        const body: unknown = await res.json()
        if (mine.signal.aborted || !Array.isArray(body)) return
        setIncidents(reconcileIncidents(body as Incident[], frames))
      } catch {
        // Keep the list on screen; the next hello tries again.
      } finally {
        if (controller === mine) controller = null
      }
    }

    const unsubscribe = subscribe((msg) => {
      if (msg.type === "hello") {
        void reread()
      } else if (msg.type === "incident") {
        if (controller !== null) frames.push(msg.item)
        setIncidents((list) => upsertIncident(list, msg.item))
      }
    })

    return () => {
      unsubscribe()
      controller?.abort()
    }
  }, [subscribe])

  return incidents
}
