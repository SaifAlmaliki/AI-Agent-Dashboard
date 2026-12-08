"use client"

import * as React from "react"

import { usePolledJson } from "@/hooks/use-polled-json"
import type { components } from "@/lib/rca/api-types"
import { metaPollIntervalMs } from "@/lib/rca/meta"

type Meta = components["schemas"]["Meta"]

type PlantMeta = {
  meta: Meta
  /** `Date.now()` on the server when the page was rendered: the first client render uses it too, so the HTML matches. */
  renderedAt: number
}

const PlantMetaContext = React.createContext<PlantMeta | null>(null)

/**
 * The one `/api/rca/meta` poll of a plant page (every 5 s in replay, every 30 s in live mode), shared by the
 * priority-stop banner (source clock) and the detection notice (heartbeat). Wrap both in it; pass the server's meta.
 */
export function PlantMetaProvider({
  initial,
  renderedAt,
  children,
}: {
  initial: Meta
  renderedAt: number
  children: React.ReactNode
}) {
  const [mode, setMode] = React.useState(initial.source_mode)
  const meta = usePolledJson<Meta>("/api/rca/meta", initial, metaPollIntervalMs(mode))
  const sourceMode = meta.source_mode
  React.useEffect(() => setMode(sourceMode), [sourceMode])

  const value = React.useMemo(() => ({ meta, renderedAt }), [meta, renderedAt])
  return <PlantMetaContext value={value}>{children}</PlantMetaContext>
}

export function usePlantMeta(): PlantMeta {
  const value = React.useContext(PlantMetaContext)
  if (value === null) throw new Error("usePlantMeta needs a <PlantMetaProvider> above it")
  return value
}
