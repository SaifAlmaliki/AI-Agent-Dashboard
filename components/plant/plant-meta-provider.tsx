"use client"

import * as React from "react"

import { usePolledJson } from "@/hooks/use-polled-json"
import type { components } from "@/lib/api/types"
import { metaPollIntervalMs } from "@/lib/rca/meta"

type Meta = components["schemas"]["Meta"]

type PlantMeta = {
  meta: Meta
}

const PlantMetaContext = React.createContext<PlantMeta | null>(null)

/**
 * The one `/api/rca/meta` poll of a plant page (every 5 s in replay, every 30 s in live mode), shared by everything on the
 * page that needs the source clock or the heartbeat: the priority-stop banner, the detection notice, the stacker grid, the
 * station list, the incident table. Wrap them in it; pass the server's meta.
 */
export function PlantMetaProvider({ initial, children }: { initial: Meta; children: React.ReactNode }) {
  const meta = usePolledJson<Meta>("/api/rca/meta", initial, (current) => metaPollIntervalMs(current.sourceMode))
  const value = React.useMemo(() => ({ meta }), [meta])
  return <PlantMetaContext value={value}>{children}</PlantMetaContext>
}

export function usePlantMeta(): PlantMeta {
  const value = React.useContext(PlantMetaContext)
  if (value === null) throw new Error("usePlantMeta needs a <PlantMetaProvider> above it")
  return value
}
