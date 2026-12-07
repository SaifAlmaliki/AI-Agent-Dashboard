"use client"

import * as React from "react"
import { usePathname } from "next/navigation"

import { TagPicker } from "@/components/plant/tag-picker"
import { TrendChart, type TrendSeries } from "@/components/plant/trend-chart"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useRcaStream } from "@/hooks/use-rca-stream"
import type { components } from "@/lib/rca/api-types"
import { plantCopy } from "@/lib/rca/copy"
import {
  RANGE_MS,
  applyLive,
  groupByAsset,
  livePoints,
  normalizeSeries,
  selectionKey,
  seriesLabel,
  trendsQuery,
  windowBounds,
  type Points,
  type TrendRange,
} from "@/lib/rca/trends"

type TagInfo = components["schemas"]["TagInfo"]
type TagPoint = components["schemas"]["TagPoint"]
type Store = Record<string, Points>

const FLUSH_MS = 250
const TAG_VALUES_MS = 2000

class LoadError extends Error {}

async function getJson<T>(url: string, signal: AbortSignal): Promise<T> {
  const res = await fetch(url, { cache: "no-store", signal })
  if (!res.ok) throw new LoadError(String(res.status))
  return (await res.json()) as T
}

/** History for `keys` over `range`, read from the source clock through the BFF: one series request per asset path. */
async function fetchSeries(keys: string[], range: TrendRange, signal: AbortSignal): Promise<Store> {
  const meta = await getJson<{ now: string }>("/api/rca/meta", signal)
  const bounds = windowBounds(meta.now, range)
  if (!bounds) throw new LoadError("clock")
  const parts = await Promise.all(
    groupByAsset(keys).map(async ({ asset, tags }) => {
      const params = new URLSearchParams({ asset, tags: tags.join(","), start: bounds.start, end: bounds.end })
      const list = await getJson<{ tag: string; points: [number, number | null][] }[]>(`/api/rca/series?${params}`, signal)
      return normalizeSeries(asset, list)
    }),
  )
  return Object.assign({}, ...parts)
}

function pick(store: Store, keys: string[]): Store {
  const wanted = new Set(keys)
  const dropped = Object.keys(store).filter((key) => !wanted.has(key))
  if (dropped.length === 0) return store
  return Object.fromEntries(Object.entries(store).filter(([key]) => wanted.has(key)))
}

/** Holds the WebSocket and hands tag messages up. It is its own component so the stream's 150 ms state updates re-render only this line of text. */
function LiveFeed({ asset, onTags }: { asset: string; onTags: (items: TagPoint[]) => void }) {
  const stream = useRcaStream({ assets: [asset] })
  const { subscribe } = stream
  React.useEffect(
    () =>
      subscribe((msg) => {
        if (msg.type === "tags") onTags(msg.items)
      }),
    [subscribe, onTags],
  )
  return (
    <p role="status" className="text-xs text-muted-foreground">
      {stream.signedOut ? plantCopy.stream.signedOut : stream.connected ? plantCopy.stream.connected : plantCopy.stream.reconnecting}
    </p>
  )
}

/**
 * The trends page's interactive part. It owns the selection, the range, the series and the URL; the chart and the picker only
 * draw what they are given. Changes load through the BFF, live points go into the series every 250 ms, and the tag list's last
 * values refresh every 2 s, so the page doesn't re-render for every point.
 */
export function TrendsView({
  asset,
  tags,
  initialKeys,
  initialRange,
  initialSeries,
}: {
  asset: string
  tags: TagInfo[]
  initialKeys: string[]
  initialRange: TrendRange
  initialSeries: Store
}) {
  const pathname = usePathname()
  const [keys, setKeys] = React.useState(initialKeys)
  const [range, setRange] = React.useState(initialRange)
  const [store, setStore] = React.useState<Store>(initialSeries)
  const [status, setStatus] = React.useState<"idle" | "loading" | "error">("idle")
  const [attempt, setAttempt] = React.useState(0)
  const [tagInfos, setTagInfos] = React.useState(tags)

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
  }, [])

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
    fetchSeries(needed, range, controller.signal)
      .then((fetched) => {
        if (controller.signal.aborted) return
        const kept = rangeChanged ? [] : keys.filter((key) => done.keys.has(key))
        loaded.current = { range, keys: new Set([...kept, ...needed]) }
        setStore((previous) => applyLive(pick(previous, keys), fetched, RANGE_MS[range]))
        setStatus("idle")
      })
      .catch(() => {
        if (!controller.signal.aborted) setStatus("error")
      })
    return () => controller.abort()
  }, [keys, range, attempt])

  const syncUrl = React.useCallback(
    (nextKeys: string[], nextRange: TrendRange) => {
      window.history.replaceState(null, "", `${pathname}?${trendsQuery({ asset, keys: nextKeys, range: nextRange })}`)
    },
    [asset, pathname],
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
  const rangeLabel = plantCopy.trends.ranges.find((item) => item.value === range)?.label ?? range

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <CardTitle>{plantCopy.trends.title}</CardTitle>
          <div role="group" aria-label={plantCopy.trends.rangeLabel} className="flex gap-1">
            {plantCopy.trends.ranges.map((item) => (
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
        </CardHeader>
        <CardContent className="space-y-3">
          {status === "error" ? (
            <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 p-3 text-sm text-destructive">
              <span>{plantCopy.trends.loadError}</span>
              <Button type="button" size="sm" variant="outline" onClick={() => setAttempt((count) => count + 1)}>
                {plantCopy.trends.retry}
              </Button>
            </div>
          ) : null}
          <TrendChart series={series} anomalyBands={[]} resetKey={range} busy={status === "loading"} rangeLabel={rangeLabel} />
          <p role="status" className="min-h-4 text-xs text-muted-foreground">
            {status === "loading" ? plantCopy.trends.loading : ""}
          </p>
          <LiveFeed asset={asset} onTags={onTags} />
        </CardContent>
      </Card>
      <TagPicker tags={tagInfos} selected={keys} onChange={changeKeys} />
    </div>
  )
}
