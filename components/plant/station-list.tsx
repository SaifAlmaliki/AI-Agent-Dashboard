"use client"

import * as React from "react"
import Link from "next/link"
import { LineChart } from "lucide-react"

import { usePlantMeta } from "@/components/plant/plant-meta-provider"
import { StatusIcon } from "@/components/plant/status-icon"
import { StreamStatus } from "@/components/plant/stream-status"
import { buttonVariants } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useRcaStream } from "@/hooks/use-rca-stream"
import { useSourceNow } from "@/hooks/use-source-now"
import type { components } from "@/lib/rca/api-types"
import { plantCopy, stackerLabel } from "@/lib/rca/copy"
import { STATUS_META, formatFreshness, formatUtcTime, type StackerState } from "@/lib/rca/status"
import { displayStates, streamHealth, tagKey } from "@/lib/rca/stream"
import { TRENDS_PATH } from "@/lib/rca/trends"
import { cn } from "@/lib/utils"

type StationSummary = components["schemas"]["StationSummary"]
type TagInfo = components["schemas"]["TagInfo"]

function formatValue(value: TagInfo["last_value"], unit: string | null): string {
  if (value === null) return plantCopy.stacker.noTagValue
  const text = typeof value === "number" ? String(Number(value.toFixed(3))) : String(value)
  return unit ? `${text} ${unit}` : text
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium tabular-nums">{children}</dd>
    </div>
  )
}

/**
 * The stacker's live state and its stations with their tags. One WebSocket (scoped to the stacker's
 * asset path) feeds both; the server-rendered values show until the first message arrives. Needs a `PlantMetaProvider`
 * above it: "Last seen" is measured on the source clock of its meta poll.
 */
export function StationList({
  stacker,
  stackerPath,
  initialState,
  stations,
  freshnessS,
}: {
  stacker: number
  stackerPath: string
  initialState: StackerState
  stations: StationSummary[]
  /** `meta.freshness_s`: after the socket has been down this long, the state shows "No data". */
  freshnessS: number
}) {
  const { meta: plantMeta } = usePlantMeta()
  const stream = useRcaStream({ assets: [stackerPath], freshnessS })
  const current = stream.states.get(stacker) ?? initialState
  const state = displayStates([current], stream.stale)[0]
  const meta = STATUS_META[state.status]
  const now = new Date(useSourceNow(plantMeta.now, [current], plantMeta.source_mode))

  return (
    <div className="space-y-6">
      <StreamStatus
        health={streamHealth(stream)}
        note={stream.stale ? plantCopy.stream.staleNoteStacker : undefined}
      />
      <Card>
        <CardContent className="flex flex-wrap items-center gap-x-8 gap-y-4">
          <div
            className={cn("flex min-h-11 items-center gap-2 rounded-lg px-4 text-base font-semibold", meta.tileClass)}
            role="status"
            aria-label={`${stackerLabel(stacker)} — ${meta.label}`}
          >
            <StatusIcon status={state.status} className="size-5" />
            {meta.label}
          </div>
          <dl className="grid grid-cols-2 gap-x-8 gap-y-3 sm:grid-cols-4">
            <Fact label={plantCopy.stacker.since}>{formatUtcTime(state.since)}</Fact>
            <Fact label={plantCopy.stacker.lastSeen}>{formatFreshness(state.last_seen, now)}</Fact>
            <Fact label={plantCopy.stacker.packmlState}>{state.packml_state ?? "—"}</Fact>
            <Fact label={plantCopy.stacker.packmlMode}>{state.packml_mode ?? "—"}</Fact>
          </dl>
          <p className="basis-full text-sm text-muted-foreground">
            {plantCopy.stacker.alarmsTitle}: {state.active_alarms === 0 ? plantCopy.stacker.noActiveAlarms : `${state.active_alarms}${state.top_alarm ? ` · ${state.top_alarm}` : ""}`}
          </p>
        </CardContent>
      </Card>

      <section aria-labelledby="stations-heading" className="space-y-3">
        <h2 id="stations-heading" className="font-heading text-lg font-medium">
          {plantCopy.stacker.stationsTitle}
        </h2>
        <div className="grid gap-4 lg:grid-cols-2">
          {stations.map((station) => (
            <Card key={station.path} size="sm">
              <CardHeader>
                <CardTitle>{station.name}</CardTitle>
                <CardAction>
                  <Link
                    href={`${TRENDS_PATH}?asset=${encodeURIComponent(station.path)}`}
                    className={buttonVariants({ variant: "outline", size: "sm", className: "min-h-9" })}
                  >
                    <LineChart aria-hidden="true" />
                    {plantCopy.stacker.openTrends}
                  </Link>
                </CardAction>
              </CardHeader>
              <CardContent>
                {station.tags.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{plantCopy.stacker.noTagValue}</p>
                ) : (
                  <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
                    {station.tags.map((tag) => {
                      const live = stream.lastTags.get(tagKey(tag.asset_path, tag.tag))
                      return (
                        <div key={tag.tag} className="flex min-w-0 items-baseline justify-between gap-3 border-b border-dashed py-1">
                          <dt className="truncate text-xs text-muted-foreground">{tag.name ?? tag.tag}</dt>
                          <dd className="shrink-0 text-sm font-medium tabular-nums">
                            {formatValue(live ? live.value : tag.last_value, live ? live.unit : tag.unit)}
                          </dd>
                        </div>
                      )
                    })}
                  </dl>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      </section>
    </div>
  )
}
