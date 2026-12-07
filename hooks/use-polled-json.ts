"use client"

import * as React from "react"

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
      try {
        const res = await fetch(url, { cache: "no-store", signal: mine.signal })
        if (!res.ok) return
        const body = (await res.json()) as T
        if (!mine.signal.aborted) setData(body)
      } catch {
        // Keep the last data; the next tick tries again.
      }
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
