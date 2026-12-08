"use client"

import * as React from "react"

import { getBffJson } from "@/lib/rca/bff"
import { applyIncidentFrame, incidentsUrl, reconcileIncidents, type Incident, type IncidentQuery } from "@/lib/rca/incidents"
import type { RcaStream } from "@/hooks/use-rca-stream"

/**
 * An incident list (the banner's open incidents, the list page's filtered table) from the server render and then from
 * the stream's `incident` frames. A frame is applied only if the incident matches `query`; one that stopped matching
 * (resolved in an "open" list, dismissed...) leaves the list. Frames are only deltas, so after any gap (the first
 * connection, a reconnect, a `lagged` reconnect, a tab that was hidden for a minute) the socket's `hello` triggers a
 * re-read of the list through the BFF and the answer replaces what is on screen. A failed re-read keeps the old list;
 * an older answer never overwrites a newer one; frames that arrive during the re-read are applied on top of it.
 *
 * `loaded` turns true after the first re-read that worked (and stays true): until then the list is only what the server
 * rendered, which a page whose own read failed passes as `[]` (see `showIncidentsLoadError`).
 *
 * `sourceNow` (epoch ms, the source clock) decides whether an incident is still inside the query's `hours`.
 * Known limits between two `hello`s, both corrected by the next re-read or a reload: a row dropped to stay within the
 * query's `limit` (or removed because it stopped matching) isn't backfilled with the next older incident, and rows don't
 * age out of the window as time passes, only when a frame for them arrives.
 * A new `initial` or `query` needs a new component (`key`): the state starts from `initial` once.
 */
export function useIncidentList(
  initial: Incident[],
  query: IncidentQuery,
  subscribe: RcaStream["subscribe"],
  sourceNow: number,
): { incidents: Incident[]; loaded: boolean } {
  const [incidents, setIncidents] = React.useState(initial)
  const [loaded, setLoaded] = React.useState(false)
  const latest = React.useRef({ query, sourceNow })
  React.useEffect(() => {
    latest.current = { query, sourceNow }
  })
  const url = incidentsUrl(query)

  React.useEffect(() => {
    let controller: AbortController | null = null
    let frames: Incident[] = []

    const reread = async () => {
      controller?.abort()
      const mine = new AbortController()
      controller = mine
      frames = []
      const result = await getBffJson<unknown>(url, mine.signal)
      // A failed re-read keeps the list on screen; the next hello tries again.
      if (result.ok && !mine.signal.aborted && Array.isArray(result.data)) {
        setIncidents(reconcileIncidents(result.data as Incident[], frames, latest.current.query, latest.current.sourceNow))
        setLoaded(true)
      }
      if (controller === mine) controller = null
    }

    const unsubscribe = subscribe((msg) => {
      if (msg.type === "hello") {
        void reread()
      } else if (msg.type === "incident") {
        if (controller !== null) frames.push(msg.item)
        setIncidents((list) => applyIncidentFrame(list, msg.item, latest.current.query, latest.current.sourceNow))
      }
    })

    return () => {
      unsubscribe()
      controller?.abort()
    }
  }, [subscribe, url])

  return { incidents, loaded }
}
