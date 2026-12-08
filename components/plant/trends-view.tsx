"use client"

import * as React from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"

import { StreamStatus } from "@/components/plant/stream-status"
import { TagPicker } from "@/components/plant/tag-picker"
import { TrendChart, type TrendSeries } from "@/components/plant/trend-chart"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useRcaStream } from "@/hooks/use-rca-stream"
import type { components } from "@/lib/rca/api-types"
import { getBffJson } from "@/lib/rca/bff"
import { plantCopy } from "@/lib/rca/copy"
import type { Anomaly } from "@/lib/rca/incidents"
import { formatUtcTime } from "@/lib/rca/status"
import { streamHealth } from "@/lib/rca/stream"
import {
  ANOMALY_LIMIT,
  RANGE_MS,
  TRENDS_PATH,
  anomalyBandsFor,
  anomalyParams,
  anomalyQuery,
  applyLive,
  groupByAsset,
  liveWindowEnd,
  livePoints,
  normalizeSeries,
  selectionKey,
  seriesLabel,
  bandsSummary,
  stackerOf,
  trendsQuery,
  pruneAnomalies,
  upsertAnomaly,
  windowBounds,
  type Points,
  type TimeWindow,
  type TrendRange,
} from "@/lib/rca/trends"

type TagInfo = components["schemas"]["TagInfo"]
type TagPoint = components["schemas"]["TagPoint"]
type Store = Record<string, Points>

const FLUSH_MS = 250
const TAG_VALUES_MS = 2000

class LoadError extends Error {}

/** `getBffJson` for the series loads, which stop at the first failure (the view shows "Couldn't load the trend data"). */
async function readJson<T>(path: string, signal: AbortSignal): Promise<T> {
  const result = await getBffJson<T>(path, signal)
  if (!result.ok) throw new LoadError(String(result.status))
  return result.data
}

/**
 * History for `keys` through the BFF, one series request per asset path: over the fixed window, or over `range` ending at
 * the source clock. `end` is the window's end in epoch ms.
 */
async function fetchSeries(
  keys: string[],
  range: TrendRange,
  fixed: TimeWindow | null,
  signal: AbortSignal,
): Promise<{ store: Store; end: number }> {
  let bounds = fixed
  if (!bounds) {
    const meta = await readJson<{ now: string }>("/api/rca/meta", signal)
    bounds = windowBounds(meta.now, range)
    if (!bounds) throw new LoadError("clock")
  }
  const window = bounds
  const parts = await Promise.all(
    groupByAsset(keys).map(async ({ asset, tags }) => {
      const params = new URLSearchParams({ asset, tags: tags.join(","), start: window.start, end: window.end })
      const list = await readJson<{ tag: string; points: [number, number | null][] }[]>(`/api/rca/series?${params}`, signal)
      return normalizeSeries(asset, list)
    }),
  )
  return { store: Object.assign({}, ...parts), end: Date.parse(window.end) }
}

function pick(store: Store, keys: string[]): Store {
  const wanted = new Set(keys)
  const dropped = Object.keys(store).filter((key) => !wanted.has(key))
  if (dropped.length === 0) return store
  return Object.fromEntries(Object.entries(store).filter(([key]) => wanted.has(key)))
}

/** Holds the WebSocket and hands tag, anomaly and hello messages up. It is its own component so the stream's 150 ms state updates re-render only this line of text. */
function LiveFeed({
  asset,
  onTags,
  onAnomaly,
  onHello,
}: {
  asset: string
  onTags: (items: TagPoint[]) => void
  onAnomaly: (item: Anomaly) => void
  onHello: () => void
}) {
  const stream = useRcaStream({ assets: [asset] })
  const { subscribe } = stream
  React.useEffect(
    () =>
      subscribe((msg) => {
        if (msg.type === "tags") onTags(msg.items)
        else if (msg.type === "anomaly") onAnomaly(msg.item)
        else if (msg.type === "hello") onHello()
      }),
    [subscribe, onTags, onAnomaly, onHello],
  )
  return <StreamStatus health={streamHealth(stream)} />
}

/**
 * The trends page's interactive part. It owns the selection, the range, the series and the URL; the chart and the picker only
 * draw what they are given. Changes load through the BFF, live points go into the series every 250 ms, and the tag list's last
 * values refresh every 2 s, so the page doesn't re-render for every point.
 *
 * With `fixedWindow` (an incident's window) the series stay on that window: no stream, no live points, no range buttons,
 * a "Back to live" link instead. Anomaly bands come from the server render. Live, they are re-read through the BFF when the
 * range changes, on "Try again" and on every stream `hello` after the first (the gap rule of the incident lists), and the
 * stream's `anomaly` frames of this stacker are upserted by id, so new anomalies appear and an open one ends when it ends
 * (frames that arrive during a re-read are applied on top of its answer), and each frame also drops the anomalies that ended
 * before the window's start, so the list can't fill up with old ones between two re-reads. The answer covers every tag of the stacker, so
 * selecting tags only filters it. `initialAnomalies` is null when a read failed: the chart is drawn without bands and a note
 * says so; frames are not collected into a list then (it would look complete), the next hello or range change re-reads.
 */
export function TrendsView({
  asset,
  tags,
  initialKeys,
  initialRange,
  initialSeries,
  fixedWindow,
  initialAnomalies,
  initialWindowEnd,
}: {
  asset: string
  tags: TagInfo[]
  initialKeys: string[]
  initialRange: TrendRange
  initialSeries: Store
  fixedWindow: TimeWindow | null
  initialAnomalies: Anomaly[] | null
  /** End of the initial series window on the source clock, epoch ms. */
  initialWindowEnd: number
}) {
  const pathname = usePathname()
  const stacker = stackerOf(asset)
  const [keys, setKeys] = React.useState(initialKeys)
  const [range, setRange] = React.useState(initialRange)
  const [store, setStore] = React.useState<Store>(initialSeries)
  const [status, setStatus] = React.useState<"idle" | "loading" | "error">("idle")
  const [attempt, setAttempt] = React.useState(0)
  const [tagInfos, setTagInfos] = React.useState(tags)
  const [anomalies, setAnomalies] = React.useState(initialAnomalies)
  const [fetchedEnd, setFetchedEnd] = React.useState(initialWindowEnd)
  const windowMs = fixedWindow ? Date.parse(fixedWindow.end) - Date.parse(fixedWindow.start) : RANGE_MS[range]

  const bandsRange = React.useRef<TrendRange | null>(initialAnomalies === null ? null : initialRange)
  const bandsRead = React.useRef<{ controller: AbortController; frames: Anomaly[] } | null>(null)
  const helloSeen = React.useRef(false)
  const windowStartRef = React.useRef(0)
  const loaded = React.useRef({ range: initialRange, keys: new Set(initialKeys) })
  const selectedRef = React.useRef(new Set(initialKeys))
  const rangeRef = React.useRef(initialRange)
  const pending = React.useRef<Store>({})
  const flushTimer = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const lastValues = React.useRef(new Map<string, TagPoint>())
  const lastDirty = React.useRef(false)

  React.useEffect(() => {
    selectedRef.current = new Set(keys)
    rangeRef.current = range
  }, [keys, range])

  const flush = React.useCallback(() => {
    flushTimer.current = undefined
    const batch = pending.current
    pending.current = {}
    setStore((previous) => applyLive(previous, batch, RANGE_MS[rangeRef.current]))
  }, [])

  const onTags = React.useCallback(
    (items: TagPoint[]) => {
      for (const item of items) {
        lastValues.current.set(selectionKey(item.asset_path, item.tag), item)
        lastDirty.current = true
      }
      const fresh = livePoints(items, selectedRef.current)
      const keysWithPoints = Object.keys(fresh)
      if (keysWithPoints.length === 0) return
      for (const key of keysWithPoints) pending.current[key] = (pending.current[key] ?? []).concat(fresh[key])
      flushTimer.current ??= setTimeout(flush, FLUSH_MS)
    },
    [flush],
  )

  React.useEffect(() => {
    if (fixedWindow) return
    const timer = setInterval(() => {
      if (!lastDirty.current) return
      lastDirty.current = false
      const latest = lastValues.current
      setTagInfos((previous) =>
        previous.map((info) => {
          const point = latest.get(selectionKey(info.asset_path, info.tag))
          return point ? { ...info, last_value: point.value, last_ts: point.timestamp, unit: point.unit ?? info.unit } : info
        }),
      )
    }, TAG_VALUES_MS)
    return () => {
      clearInterval(timer)
      clearTimeout(flushTimer.current)
    }
  }, [fixedWindow])

  React.useEffect(() => {
    const done = loaded.current
    const rangeChanged = done.range !== range
    const needed = rangeChanged ? keys : keys.filter((key) => !done.keys.has(key))
    if (needed.length === 0) {
      setStatus("idle")
      setStore((previous) => pick(previous, keys))
      return
    }
    const controller = new AbortController()
    setStatus("loading")
    fetchSeries(needed, range, fixedWindow, controller.signal)
      .then((fetched) => {
        if (controller.signal.aborted) return
        const kept = rangeChanged ? [] : keys.filter((key) => done.keys.has(key))
        loaded.current = { range, keys: new Set([...kept, ...needed]) }
        setStore((previous) => applyLive(pick(previous, keys), fetched.store, windowMs))
        setFetchedEnd(fetched.end)
        setStatus("idle")
      })
      .catch(() => {
        if (!controller.signal.aborted) setStatus("error")
      })
    return () => controller.abort()
  }, [keys, range, attempt, fixedWindow, windowMs])

  /** Reads the anomalies for `forRange` through the BFF. A newer read aborts the older one; a failure leaves the chart without bands. */
  const readBands = React.useCallback(
    (forRange: TrendRange) => {
      bandsRead.current?.controller.abort()
      const mine = { controller: new AbortController(), frames: [] as Anomaly[] }
      bandsRead.current = mine
      getBffJson<Anomaly[]>(`/api/rca/anomalies?${anomalyQuery(anomalyParams({ stacker, range: forRange }))}`, mine.controller.signal).then((result) => {
        if (bandsRead.current === mine) bandsRead.current = null
        if (mine.controller.signal.aborted) return
        bandsRange.current = result.ok ? forRange : null
        setAnomalies(result.ok ? mine.frames.reduce(upsertAnomaly, result.data) : null)
      })
    },
    [stacker],
  )

  React.useEffect(() => {
    if (fixedWindow || bandsRange.current === range) return
    readBands(range)
    return () => bandsRead.current?.controller.abort()
  }, [fixedWindow, range, attempt, readBands])

  const onAnomaly = React.useCallback(
    (item: Anomaly) => {
      if (item.stacker !== stacker) return
      bandsRead.current?.frames.push(item)
      setAnomalies((list) => (list === null ? null : pruneAnomalies(upsertAnomaly(list, item), windowStartRef.current)))
    },
    [stacker],
  )

  const onHello = React.useCallback(() => {
    const first = !helloSeen.current
    helloSeen.current = true
    if (!first || (bandsRange.current === null && bandsRead.current === null)) readBands(rangeRef.current)
  }, [readBands])

  const retry = () => {
    bandsRange.current = null
    setAttempt((count) => count + 1)
  }

  const syncUrl = React.useCallback(
    (nextKeys: string[], nextRange: TrendRange) => {
      const when = fixedWindow ? { from: fixedWindow.start, to: fixedWindow.end } : { range: nextRange }
      window.history.replaceState(null, "", `${pathname}?${trendsQuery({ asset, keys: nextKeys, ...when })}`)
    },
    [asset, pathname, fixedWindow],
  )

  const changeKeys = React.useCallback(
    (next: string[]) => {
      setKeys(next)
      syncUrl(next, rangeRef.current)
    },
    [syncUrl],
  )

  const changeRange = (next: TrendRange) => {
    if (next === range) return
    setRange(next)
    syncUrl(keys, next)
  }

  const series = React.useMemo<TrendSeries[]>(
    () => keys.map((key) => ({ key, label: seriesLabel(key), points: store[key] ?? [] })),
    [keys, store],
  )

  const endMs = fixedWindow ? Date.parse(fixedWindow.end) : liveWindowEnd(store, fetchedEnd)
  const startMs = fixedWindow ? Date.parse(fixedWindow.start) : endMs - RANGE_MS[range]
  React.useEffect(() => {
    windowStartRef.current = startMs
  }, [startMs])
  const bands = React.useMemo(
    () => (anomalies ? anomalyBandsFor(anomalies, keys, startMs, endMs) : []),
    [anomalies, keys, startMs, endMs],
  )

  const copy = plantCopy.trends
  const windowStart = fixedWindow ? formatUtcTime(fixedWindow.start, { seconds: true }) : ""
  const windowEnd = fixedWindow ? formatUtcTime(fixedWindow.end, { seconds: true }) : ""
  const summary = `${(fixedWindow ? copy.chartSummaryFixed : copy.chartSummary)
    .replace("{count}", String(keys.length))
    .replace("{range}", copy.ranges.find((item) => item.value === range)?.label ?? range)
    .replace("{start}", windowStart)
    .replace("{end}", windowEnd)} ${bandsSummary(bands)}`.trim()

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <CardTitle>{copy.title}</CardTitle>
          {fixedWindow ? (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm tabular-nums text-muted-foreground">
                {copy.fixedWindow.replace("{start}", windowStart).replace("{end}", windowEnd)}
              </p>
              <Link
                href={`${TRENDS_PATH}?${trendsQuery({ asset, keys })}`}
                className={buttonVariants({ variant: "outline", size: "sm", className: "min-h-9" })}
              >
                {copy.backToLive}
              </Link>
            </div>
          ) : (
            <div role="group" aria-label={copy.rangeLabel} className="flex gap-1">
              {copy.ranges.map((item) => (
                <Button
                  key={item.value}
                  type="button"
                  size="sm"
                  variant={item.value === range ? "default" : "outline"}
                  aria-pressed={item.value === range}
                  className="min-h-9"
                  onClick={() => changeRange(item.value)}
                >
                  {item.label}
                </Button>
              ))}
            </div>
          )}
        </CardHeader>
        <CardContent className="space-y-3">
          {status === "error" ? (
            <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 p-3 text-sm text-destructive">
              <span>{plantCopy.trends.loadError}</span>
              <Button type="button" size="sm" variant="outline" onClick={retry}>
                {plantCopy.trends.retry}
              </Button>
            </div>
          ) : null}
          <TrendChart
            series={series}
            anomalyBands={bands}
            resetKey={fixedWindow ? `${fixedWindow.start}|${fixedWindow.end}` : range}
            busy={status === "loading"}
            summary={summary}
          />
          <p role="status" className="min-h-4 text-xs text-muted-foreground">
            {status === "loading" ? copy.loading : ""}
          </p>
          {anomalies === null ? <p className="text-xs text-muted-foreground">{copy.anomaliesError}</p> : null}
          {anomalies !== null && anomalies.length >= ANOMALY_LIMIT ? (
            <p className="text-xs text-muted-foreground">{copy.anomaliesTruncated}</p>
          ) : null}
          {fixedWindow ? null : <LiveFeed asset={asset} onTags={onTags} onAnomaly={onAnomaly} onHello={onHello} />}
        </CardContent>
      </Card>
      <TagPicker tags={tagInfos} selected={keys} onChange={changeKeys} />
    </div>
  )
}
