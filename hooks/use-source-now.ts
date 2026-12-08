"use client"

import * as React from "react"

import { sourceNowMs } from "@/lib/rca/incidents"

const TICK_MS = 5000

/**
 * The twin's "now" in epoch ms (the source clock; weeks behind the wall clock during a replay). Starts at the server's
 * `meta.now`, moves forward with the wall time every 5 s, and jumps ahead when a stacker's `last_seen` is newer.
 * Pass the stream's states so a live page keeps up with the data. Don't use it for `isDetectionPaused`: that needs `Date.now()`.
 */
export function useSourceNow(serverNow: string, states: Iterable<{ last_seen: string | null }> = []): number {
  const [elapsedMs, setElapsedMs] = React.useState(0)

  React.useEffect(() => {
    const startedAt = Date.now()
    const timer = setInterval(() => setElapsedMs(Date.now() - startedAt), TICK_MS)
    return () => clearInterval(timer)
  }, [])

  return sourceNowMs(serverNow, states, elapsedMs)
}
