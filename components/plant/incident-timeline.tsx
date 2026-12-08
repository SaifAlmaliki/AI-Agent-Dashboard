import { FilterLinks, type FilterLink } from "@/components/plant/filter-links"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { plantCopy } from "@/lib/rca/copy"
import type { TimelineItem } from "@/lib/rca/incidents"
import { STATUS_META, STATUS_ORDER } from "@/lib/rca/status"
import { STATION_ORDER, describeFlapping, describeItem, layoutTimeline, type Mark, type Span } from "@/lib/rca/timeline"
import { cn } from "@/lib/utils"

const copy = plantCopy.incidents.detail

// Drawing units: the SVG scales to its container, so these only set proportions.
const WIDTH = 960
const LABEL_W = 44
const PAD_R = 16
const ROW_H = 48
const AXIS_H = 28
const PLOT_W = WIDTH - LABEL_W - PAD_R
const MACHINE_STATION = STATION_ORDER[0]

const px = (x: number) => LABEL_W + x * PLOT_W

const TRIANGLE = "M0,-7 L6.5,5 L-6.5,5 Z"
const DIAMOND = "M0,-7 L6,0 L0,7 L-6,0 Z"

// Whole class names, so Tailwind finds them. A reset alarm is hollow.
const ALARM_CLASS = {
  alarm: { active: "fill-destructive stroke-destructive", reset: "fill-background stroke-destructive" },
  warning: { active: "fill-foreground stroke-foreground", reset: "fill-background stroke-foreground" },
  info: { active: "fill-muted-foreground stroke-muted-foreground", reset: "fill-background stroke-muted-foreground" },
} as const

function markClass(mark: Mark): string {
  if (mark.kind === "mode") return "fill-primary stroke-background"
  if (mark.ignored) return "fill-muted-foreground/40 stroke-background"
  const tone = ALARM_CLASS[mark.item.alert_type === "info" || mark.item.alert_type === "warning" ? mark.item.alert_type : "alarm"]
  return mark.item.alarm_state === "reset" ? tone.reset : tone.active
}

function spanClass(span: Span): string {
  return span.kind === "stop" ? "fill-foreground" : "fill-primary/20 stroke-primary"
}

/**
 * One time axis, one row per station: PackML bands (row M), stops, anomalies, mode changes and alarms. Pure drawing:
 * `layoutTimeline` does the geometry. Every shape has a `<title>` (the hover text); the `<details>` list below is the
 * accessible equivalent, so the SVG itself is one image to a screen reader. Needs no client JS.
 */
export function IncidentTimeline({
  items,
  windowStart,
  windowEnd,
  filters,
}: {
  items: TimelineItem[]
  windowStart: string
  windowEnd: string
  filters: FilterLink[]
}) {
  const { rows, ticks, list } = layoutTimeline(items, windowStart, windowEnd)
  const height = rows.length * ROW_H + AXIS_H

  return (
    <Card>
      <CardHeader className="gap-3">
        <CardTitle>{copy.timelineTitle}</CardTitle>
        <p className="text-sm text-muted-foreground">{copy.timelineHint}</p>
        <FilterLinks label={copy.togglesLabel} options={filters} />
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="overflow-x-auto">
          <svg
            viewBox={`0 0 ${WIDTH} ${height}`}
            role="img"
            aria-label={copy.timelineTitle}
            className="h-auto w-full min-w-[720px]"
          >
            {ticks.map((tick) => (
              <g key={tick.at}>
                <line x1={px(tick.x)} x2={px(tick.x)} y1={0} y2={rows.length * ROW_H} className="stroke-border" strokeWidth={1} />
                <text x={px(tick.x)} y={rows.length * ROW_H + 18} textAnchor="middle" className="fill-muted-foreground text-[11px] tabular-nums">
                  {tick.label}
                </text>
              </g>
            ))}

            {rows.map((row, index) => {
              const top = index * ROW_H
              const cy = top + ROW_H / 2
              const machine = row.station === MACHINE_STATION
              // Row M stacks PackML band, stop bar and marks; the other rows have one lane.
              const bandY = top + 4
              const stopY = top + 21
              const spanY = machine ? bandY : cy - 8
              const markY = machine ? top + 40 : cy
              return (
                <g key={row.station}>
                  <line x1={LABEL_W} x2={WIDTH - PAD_R} y1={top + ROW_H} y2={top + ROW_H} className="stroke-border" strokeWidth={1} />
                  <text x={LABEL_W - 12} y={cy + 4} textAnchor="end" className="fill-muted-foreground text-xs font-medium">
                    {row.station}
                  </text>

                  {row.packml.map((band, bandIndex) =>
                    band.status === "flapping" ? (
                      <g key={`flap-${bandIndex}`}>
                        {/* The existing `status-hatched` utility is a CSS background, so it needs an HTML box inside the SVG. */}
                        <foreignObject x={px(band.x0)} y={bandY} width={Math.max(3, px(band.x1) - px(band.x0))} height={14}>
                          <div className="size-full bg-status-unknown status-hatched" />
                        </foreignObject>
                        <rect
                          x={px(band.x0)}
                          y={bandY}
                          width={Math.max(3, px(band.x1) - px(band.x0))}
                          height={14}
                          className="fill-transparent stroke-status-unknown"
                          strokeWidth={1}
                        >
                          <title>{describeFlapping(band)}</title>
                        </rect>
                      </g>
                    ) : (
                      <rect
                        key={`band-${bandIndex}`}
                        x={px(band.x0)}
                        y={bandY}
                        width={Math.max(1, px(band.x1) - px(band.x0))}
                        height={14}
                        className={STATUS_META[band.status].fillClass}
                      >
                        <title>{describeItem(band.item)}</title>
                      </rect>
                    ),
                  )}
                  {row.spans.map((span, spanIndex) => (
                    <rect
                      key={`${span.kind}-${spanIndex}`}
                      x={px(span.x0)}
                      y={span.kind === "stop" ? stopY : spanY}
                      width={Math.max(2, px(span.x1) - px(span.x0))}
                      height={span.kind === "stop" ? 10 : 16}
                      rx={2}
                      strokeWidth={1.5}
                      className={spanClass(span)}
                    >
                      <title>{describeItem(span.item)}</title>
                    </rect>
                  ))}

                  {row.marks.map((mark, markIndex) => (
                    <path
                      key={`${mark.kind}-${markIndex}`}
                      d={mark.kind === "mode" ? DIAMOND : TRIANGLE}
                      transform={`translate(${px(mark.x)} ${markY})`}
                      strokeWidth={mark.kind === "alarm" && mark.item.alarm_state === "reset" ? 1.5 : 1}
                      className={markClass(mark)}
                    >
                      <title>{describeItem(mark.item)}</title>
                    </path>
                  ))}
                </g>
              )
            })}
          </svg>
        </div>

        <Legend />

        <details className="rounded-lg border bg-background">
          <summary className="min-h-11 cursor-pointer px-3 py-3 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
            {copy.itemsSummary} ({list.length})
          </summary>
          {list.length === 0 ? (
            <p className="px-3 pb-3 text-sm text-muted-foreground">{copy.itemsEmpty}</p>
          ) : (
            <ol className="max-h-96 divide-y overflow-y-auto border-t text-sm">
              {list.map((entry) => (
                <li key={entry.key} className="px-3 py-2 tabular-nums">
                  {entry.text}
                </li>
              ))}
            </ol>
          )}
        </details>
      </CardContent>
    </Card>
  )
}

function Legend() {
  const legend = copy.legend
  return (
    <ul aria-label={legend.label} className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-muted-foreground">
      {STATUS_ORDER.map((status) => (
        <li key={status} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={cn("size-3 rounded-sm", STATUS_META[status].dotClass)} />
          {legend.packml}: {STATUS_META[status].label}
        </li>
      ))}
      <li className="flex items-center gap-1.5">
        <span aria-hidden="true" className="size-3 rounded-sm bg-status-unknown status-hatched ring-1 ring-foreground/20" />
        {legend.flapping}
      </li>
      <LegendShape label={legend.alarm} d={TRIANGLE} className={ALARM_CLASS.alarm.active} />
      <LegendShape label={legend.warning} d={TRIANGLE} className={ALARM_CLASS.warning.active} />
      <LegendShape label={legend.info} d={TRIANGLE} className={ALARM_CLASS.info.active} />
      <LegendShape label={legend.ignored} d={TRIANGLE} className="fill-muted-foreground/40 stroke-background" />
      <LegendShape label={legend.reset} d={TRIANGLE} className={ALARM_CLASS.alarm.reset} />
      <LegendShape label={legend.mode} d={DIAMOND} className="fill-primary stroke-background" />
      <li className="flex items-center gap-1.5">
        <span aria-hidden="true" className="h-3 w-4 rounded-sm border-[1.5px] border-primary bg-primary/20" />
        {legend.anomaly}
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden="true" className="h-2.5 w-4 rounded-sm bg-foreground" />
        {legend.stop}
      </li>
    </ul>
  )
}

function LegendShape({ label, d, className }: { label: string; d: string; className: string }) {
  return (
    <li className="flex items-center gap-1.5">
      <svg aria-hidden="true" viewBox="-8 -8 16 16" className="size-4">
        <path d={d} strokeWidth={1.5} className={className} />
      </svg>
      {label}
    </li>
  )
}
