"use client"

import * as React from "react"

import { getBffJson } from "@/lib/rca/bff"

const DEFAULT_INTERVAL_MS = 30_000

/**
 * Starts from server-rendered data, then re-reads `url` every 30 s while the tab is visible (and when it
 * becomes visible again). A failed or non-JSON answer keeps what is on screen.
 */
export function usePolledJson<T>(url: string, initial: T, intervalMs: number = DEFAULT_INTERVAL_MS): T {
  const [data, setData] = React.useState(initial)

  React.useEffect(() => {
    let controller: AbortController | null = null

    const reload = async () => {
      controller?.abort()
      const mine = new AbortController()
      controller = mine
      const result = await getBffJson<T>(url, mine.signal)
      // A failure keeps the last data; the next tick tries again.
      if (result.ok && !mine.signal.aborted) setData(result.data)
    }

    const refresh = () => {
      if (document.visibilityState === "visible") void reload()
    }

    const timer = setInterval(refresh, intervalMs)
    document.addEventListener("visibilitychange", refresh)
    return () => {
      clearInterval(timer)
      document.removeEventListener("visibilitychange", refresh)
      controller?.abort()
    }
  }, [url, intervalMs])

  return data
}
