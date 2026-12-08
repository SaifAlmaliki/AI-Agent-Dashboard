"use client"

import * as React from "react"
import { Brush, CartesianGrid, Line, LineChart, ReferenceArea, XAxis, YAxis } from "recharts"

import { Button } from "@/components/ui/button"
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart"
import { plantCopy } from "@/lib/rca/copy"
import { formatUtcTime } from "@/lib/rca/status"
import { mergeRows, type AnomalyBand, type ChartRow, type Points } from "@/lib/rca/trends"
import { cn } from "@/lib/utils"

export type TrendSeries = {
  /** Selection key, `asset_path|tag`. */
  key: string
  /** "E · e_stacking_separator_tension" */
  label: string
  points: Points
}

/** The theme's five chart colours as literal classes. Past five series the line is dashed so it can still be told apart. */
const SWATCH_CLASS = ["bg-chart-1", "bg-chart-2", "bg-chart-3", "bg-chart-4", "bg-chart-5"] as const
const BORDER_CLASS = ["border-chart-1", "border-chart-2", "border-chart-3", "border-chart-4", "border-chart-5"] as const
const DASH = "6 3"

const dataKey = (index: number) => `s${index}`
const seriesColor = (index: number) => `var(--chart-${(index % SWATCH_CLASS.length) + 1})`
const isoOf = (time: number) => new Date(time).toISOString()
const formatTime = (time: number) => formatUtcTime(Number.isFinite(time) ? isoOf(time) : null)

/**
 * Multi-series line chart with a Brush for zoom. Props in, chart out: it fetches nothing. While zoomed the chart
 * holds the rows it had when the zoom started, because new points would otherwise pull the Brush back to the end.
 * `resetKey` (the range, say) starts a fresh view when it changes.
 */
export function TrendChart({
  series,
  anomalyBands,
  resetKey = "",
  busy = false,
  summary,
}: {
  series: TrendSeries[]
  anomalyBands: AnomalyBand[]
  resetKey?: string
  busy?: boolean
  /** The chart's text description for screen readers. */
  summary: string
}) {
  const seriesKeys = series.map((item) => item.key).join(",")
  const signature = `${resetKey}#${seriesKeys}`
  const [chartVersion, setChartVersion] = React.useState(0)
  const [frozen, setFrozen] = React.useState<{ signature: string; rows: ChartRow[] } | null>(null)

  const liveRows = React.useMemo(
    () => mergeRows(series.map((item, index) => ({ key: dataKey(index), points: item.points }))),
    [series],
  )
  const zoomed = frozen !== null && frozen.signature === signature
  const rows = zoomed ? frozen.rows : liveRows
  const rowsRef = React.useRef(rows)
  rowsRef.current = rows

  const config = React.useMemo<ChartConfig>(
    () =>
      Object.fromEntries(
        series.map((item, index) => [dataKey(index), { label: item.label, color: seriesColor(index) }]),
      ),
    [series],
  )

  const onBrush = React.useCallback(
    (range: { startIndex: number; endIndex: number }) => {
      const current = rowsRef.current
      const full = range.startIndex === 0 && range.endIndex === current.length - 1
      setFrozen((previous) => {
        if (full) return null
        if (previous && previous.signature === signature) return previous
        return { signature, rows: current }
      })
    },
    [signature],
  )

  const resetZoom = () => {
    setFrozen(null)
    setChartVersion((version) => version + 1)
  }

  if (series.length === 0) {
    return <p className="py-16 text-center text-sm text-muted-foreground">{plantCopy.trends.emptySelection}</p>
  }
  if (liveRows.length === 0) {
    return <p className="py-16 text-center text-sm text-muted-foreground">{plantCopy.trends.noPoints}</p>
  }

  return (
    <figure className={cn("space-y-3", busy && "opacity-60")} aria-busy={busy} aria-label={plantCopy.trends.chartLabel}>
      <figcaption className="sr-only">{summary}</figcaption>
      <ChartContainer
        config={config}
        className="aspect-auto h-[22rem] w-full justify-start [&_.recharts-brush-texts_text]:fill-muted-foreground"
      >
        <LineChart key={chartVersion} data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} accessibilityLayer>
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            tickFormatter={formatTime}
            tickCount={5}
            minTickGap={48}
            tickLine={false}
            axisLine={false}
          />
          <YAxis width={52} tickLine={false} axisLine={false} domain={["auto", "auto"]} />
          <ChartTooltip
            content={
              <ChartTooltipContent
                indicator="line"
                labelFormatter={(_, payload) => {
                  const time = payload?.[0]?.payload?.t
                  return typeof time === "number" ? formatTime(time) : ""
                }}
              />
            }
          />
          {anomalyBands.map((band, index) => {
            const at = series.findIndex((item) => item.key === band.key)
            const color = at < 0 ? "var(--destructive)" : seriesColor(at)
            return (
              <ReferenceArea
                key={`${band.key}-${band.start}-${index}`}
                x1={band.start}
                x2={band.end}
                fill={color}
                fillOpacity={0.15}
                stroke={color}
                strokeOpacity={0.8}
                ifOverflow="hidden"
                label={
                  at < 0
                    ? undefined
                    : { value: series[at].label, position: "insideTopLeft", fill: color, fontSize: 10, offset: 4 + (at % 5) * 12 }
                }
              />
            )
          })}
          {series.map((item, index) => (
            <Line
              key={item.key}
              dataKey={dataKey(index)}
              name={item.label}
              type="monotone"
              stroke={`var(--color-${dataKey(index)})`}
              strokeWidth={1.75}
              strokeDasharray={index >= SWATCH_CLASS.length ? DASH : undefined}
              dot={false}
              connectNulls
              isAnimationActive={false}
            />
          ))}
          <Brush
            dataKey="t"
            height={28}
            travellerWidth={8}
            stroke="var(--border)"
            fill="var(--muted)"
            tickFormatter={formatTime}
            onChange={onBrush}
          />
        </LineChart>
      </ChartContainer>

      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <ul aria-label={plantCopy.trends.legendLabel} className="flex min-w-0 flex-wrap gap-x-4 gap-y-1.5 text-xs">
          {series.map((item, index) => (
            <li key={item.key} className="flex min-w-0 items-center gap-1.5">
              <span
                aria-hidden="true"
                className={cn(
                  "w-5 shrink-0",
                  index < SWATCH_CLASS.length
                    ? cn("h-0.5 rounded-full", SWATCH_CLASS[index])
                    : cn("h-0 border-t-2 border-dashed", BORDER_CLASS[index % BORDER_CLASS.length]),
                )}
              />
              <span className="truncate font-mono">{item.label}</span>
            </li>
          ))}
          {anomalyBands.length > 0 ? (
            <li className="flex items-center gap-1.5">
              <span aria-hidden="true" className="h-3 w-5 shrink-0 rounded-sm border border-muted-foreground bg-muted-foreground/20" />
              <span>{plantCopy.trends.anomalyLegend}</span>
            </li>
          ) : null}
        </ul>
        <div className="flex items-center gap-2 text-xs text-muted-foreground" role="status">
          {zoomed ? (
            <>
              <span>{plantCopy.trends.zoomPaused}</span>
              <Button type="button" variant="outline" size="sm" onClick={resetZoom}>
                {plantCopy.trends.resetZoom}
              </Button>
            </>
          ) : (
            <span>{plantCopy.trends.zoomHint}</span>
          )}
        </div>
      </div>
    </figure>
  )
}
