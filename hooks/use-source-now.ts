"use client"

import * as React from "react"

import { elapsedFor, sourceNowForMode } from "@/lib/rca/incidents"

const TICK_MS = 5000

/**
 * The twin's "now" in epoch ms (the source clock; weeks behind the wall clock during a replay). Starts at `serverNow`
 * (`meta.now`), moves forward with the wall time every 5 s, and jumps ahead when a stacker's `last_seen` is newer.
 * Pass the stream's states so a live page keeps up with the data. Don't use it for `isDetectionPaused`: that needs `Date.now()`.
 *
 * `mode` is for a page that keeps re-reading `meta.now`: in "replay" the source clock isn't the wall clock (it stands
 * still while paused, runs fast at 10x), so the polled `serverNow` is used as it is. A new `serverNow` restarts the wall delta:
 * the elapsed time is stored with the `serverNow` it was counted for and ignored for any other, so the render that first sees
 * a new `serverNow` already starts from zero (no one-frame jump forward by the old delta).
 */
export function useSourceNow(
  serverNow: string,
  states: Iterable<{ last_seen: string | null }> = [],
  mode: "live" | "replay" | null = null,
): number {
  const [measured, setMeasured] = React.useState({ serverNow, elapsedMs: 0 })

  React.useEffect(() => {
    const startedAt = Date.now()
    const timer = setInterval(() => setMeasured({ serverNow, elapsedMs: Date.now() - startedAt }), TICK_MS)
    return () => clearInterval(timer)
  }, [serverNow])

  return sourceNowForMode(mode, serverNow, states, elapsedFor(measured, serverNow))
}
