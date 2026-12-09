"use client"

import * as React from "react"

import { elapsedFor, sourceNowForMode } from "@/lib/rca/incidents"

const TICK_MS = 5000

/**
 * The twin's "now" in epoch ms (the source clock; weeks behind the wall clock during a replay). Starts at `metaNow`
 * (`meta.now`), moves forward with the wall time every 5 s, and jumps ahead when a stacker's `lastSeen` is newer.
 * Pass the stream's states so a live page keeps up with the data. Not for `isDetectionPaused`: that compares two wall-clock times of the same `/v1/meta` answer.
 *
 * `mode` is for a page that keeps re-reading `meta.now`: in "replay" the source clock isn't the wall clock (it stands
 * still while paused, runs fast at 10x), so the polled `metaNow` is used as it is. A new `metaNow` restarts the wall delta:
 * the elapsed time is stored with the `metaNow` it was counted for and ignored for any other, so the render that first sees
 * a new `metaNow` already starts from zero (no one-frame jump forward by the old delta).
 */
export function useSourceNow(
  metaNow: string,
  states: Iterable<{ lastSeen: string | null }> = [],
  mode: "live" | "replay" | null = null,
): number {
  const [measured, setMeasured] = React.useState({ metaNow, elapsedMs: 0 })

  React.useEffect(() => {
    const startedAt = Date.now()
    const timer = setInterval(() => setMeasured({ metaNow, elapsedMs: Date.now() - startedAt }), TICK_MS)
    return () => clearInterval(timer)
  }, [metaNow])

  return sourceNowForMode(mode, metaNow, states, elapsedFor(measured, metaNow))
}
