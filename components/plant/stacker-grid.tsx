"use client"

import * as React from "react"
import Link from "next/link"

import { usePlantMeta } from "@/components/plant/plant-meta-provider"
import { StatusIcon } from "@/components/plant/status-icon"
import { StreamStatus } from "@/components/plant/stream-status"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useRcaStream } from "@/hooks/use-rca-stream"
import { useSourceNow } from "@/hooks/use-source-now"
import { plantCopy, stackerLabel, stackerNumber } from "@/lib/rca/copy"
import { STATUS_META, STATUS_ORDER, formatFreshness, statusCounts, type StackerState } from "@/lib/rca/status"
import { displayStates, streamHealth } from "@/lib/rca/stream"
import { cn } from "@/lib/utils"

const TILE_CLASS =
  "flex min-h-14 flex-1 flex-col items-center justify-center gap-1 rounded-lg px-1 py-2 text-sm font-semibold tabular-nums"

/** Newest `last_seen` across all stackers, or null while nothing has been heard. */
function newestSeen(states: StackerState[]): string | null {
  let best: string | null = null
  let bestMs = -Infinity
  for (const state of states) {
    const ms = state.last_seen === null ? NaN : Date.parse(state.last_seen)
    if (!Number.isNaN(ms) && ms > bestMs) {
      bestMs = ms
      best = state.last_seen
    }
  }
  return best
}

/**
 * The 8 x 4 board of stackers. States start from the server's data and then follow the WebSocket
 * (`assets: []`: states only, no tag traffic). Only the pilot stackers link to a page. Needs a `PlantMetaProvider` above it:
 * "5 s ago" is measured on the source clock of its meta poll (in a replay that is the replayed time, not the wall clock).
 */
export function StackerGrid({
  initialStates,
  pilotStackers,
  freshnessS,
}: {
  initialStates: StackerState[]
  pilotStackers: number[]
  /** `meta.freshness_s`: after the socket has been down this long, tiles show "No data". */
  freshnessS: number
}) {
  const { meta } = usePlantMeta()
  const stream = useRcaStream({ assets: [], freshnessS })

  const states = React.useMemo(() => {
    const merged = new Map(initialStates.map((state) => [state.stacker, state]))
    for (const [stacker, state] of stream.states) merged.set(stacker, state)
    return [...merged.values()].sort((a, b) => a.stacker - b.stacker)
  }, [initialStates, stream.states])

  const now = new Date(useSourceNow(meta.now, states, meta.source_mode))
  const shown = displayStates(states, stream.stale)
  const counts = statusCounts(shown)
  const freshness = formatFreshness(newestSeen(states), now)
  const pilot = new Set(pilotStackers)

  return (
    <Card>
      <CardHeader className="gap-3">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
          <CardTitle>{plantCopy.overview.statusCardTitle}</CardTitle>
          <p className="text-sm text-muted-foreground">
            {states.length} {plantCopy.overview.mapped} · {freshness}
          </p>
        </div>
        <StreamStatus
          health={streamHealth(stream)}
          note={stream.stale ? plantCopy.stream.staleNote : undefined}
        />
        <ul aria-label={plantCopy.overview.summaryLabel} className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
          {STATUS_ORDER.map((status) => (
            <li key={status} className="flex items-center gap-2">
              <span aria-hidden="true" className={cn("size-3.5 rounded-sm", STATUS_META[status].dotClass)} />
              <span>{STATUS_META[status].label}</span>
              <span className="font-semibold tabular-nums">{counts[status]}</span>
            </li>
          ))}
        </ul>
      </CardHeader>
      <CardContent>
        <ul aria-label={plantCopy.overview.gridLabel} className="grid grid-cols-4 gap-2 sm:grid-cols-8">
          {shown.map((state) => {
            const name = `${stackerLabel(state.stacker)} — ${STATUS_META[state.status].label}`
            const content = (
              <>
                <span>{stackerNumber(state.stacker)}</span>
                <StatusIcon status={state.status} className="size-4" />
              </>
            )
            return (
              <li key={state.stacker} className="flex">
                {pilot.has(state.stacker) ? (
                  <Link
                    href={`/dashboard/plant/stackers/${state.stacker}`}
                    aria-label={name}
                    className={cn(
                      TILE_CLASS,
                      STATUS_META[state.status].tileClass,
                      "ring-2 ring-primary ring-offset-2 ring-offset-card outline-none transition-shadow hover:ring-offset-4 focus-visible:ring-3 focus-visible:ring-ring focus-visible:ring-offset-4",
                    )}
                  >
                    {content}
                  </Link>
                ) : (
                  <Tooltip>
                    <TooltipTrigger
                      render={
                        <div
                          role="link"
                          aria-disabled="true"
                          aria-label={`${name}, ${plantCopy.overview.notInPilotTooltip.toLowerCase()}`}
                          className={cn(TILE_CLASS, STATUS_META[state.status].tileClass, "cursor-default")}
                        />
                      }
                    >
                      {content}
                    </TooltipTrigger>
                    <TooltipContent>{plantCopy.overview.notInPilotTooltip}</TooltipContent>
                  </Tooltip>
                )}
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}
