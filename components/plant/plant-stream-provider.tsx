"use client"

import * as React from "react"

import { useRcaStream, type RcaStream } from "@/hooks/use-rca-stream"
import { createStreamShare, type StreamShare } from "@/lib/rca/stream-share"

type PlantStream = { stream: RcaStream; share: StreamShare }

const PlantStreamContext = React.createContext<PlantStream | null>(null)

/**
 * The one live WebSocket of a plant page. Everything on the page that follows the stream (the stacker grid, the
 * priority-stop banner, the incident table, the station list, the incident page's refresh) reads it through
 * `usePlantStream` instead of opening its own, so the overview holds one socket, not two. The socket opens when the first of
 * them mounts and closes when the last one leaves (`createStreamShare`). `assets` are the asset-path prefixes whose tag values
 * are forwarded (none: states, alarms and incidents only); `freshnessS` is `meta.freshnessS`. Don't wrap a page whose assets
 * change while it is open (the trends view owns its stream).
 */
export function PlantStreamProvider({
  assets,
  freshnessS,
  children,
}: {
  assets: string[]
  freshnessS: number
  children: React.ReactNode
}) {
  const [listening, setListening] = React.useState(false)
  const stream = useRcaStream({ assets, freshnessS, enabled: listening })
  const [share] = React.useState(() =>
    createStreamShare(() => {
      setListening(true)
      return () => setListening(false)
    }),
  )
  return <PlantStreamContext value={{ stream, share }}>{children}</PlantStreamContext>
}

/** The page's shared stream; the component counts as a subscriber while it is mounted. Needs a `PlantStreamProvider` above it. */
export function usePlantStream(): RcaStream {
  const value = React.useContext(PlantStreamContext)
  if (value === null) throw new Error("usePlantStream needs a <PlantStreamProvider> above it")
  const { share } = value
  React.useEffect(() => share.acquire(), [share])
  return value.stream
}
