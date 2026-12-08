"use client"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { usePolledJson } from "@/hooks/use-polled-json"
import type { components } from "@/lib/rca/api-types"
import { plantCopy, stackerNumber } from "@/lib/rca/copy"
import { cn } from "@/lib/utils"

type TopAlarm = components["schemas"]["TopAlarm"]

const HOURS = 24

/** Heat levels as literal classes (Tailwind only emits classes it can read in the source). 0 is the empty cell. */
const HEAT_CLASS = ["bg-muted", "bg-primary/25", "bg-primary/50", "bg-primary/75", "bg-primary"] as const

function heatLevel(value: number, max: number): number {
  if (value <= 0 || max <= 0) return 0
  return Math.min(4, Math.max(1, Math.ceil((value / max) * 4)))
}

function HeatStrip({ buckets }: { buckets: number[] }) {
  const max = Math.max(0, ...buckets)
  return (
    <div
      role="img"
      aria-label={`${plantCopy.overview.heatStripLabel}: ${buckets.join(", ")}`}
      className="grid h-6 gap-0.5"
      style={{ gridTemplateColumns: `repeat(${buckets.length}, minmax(0, 1fr))` }}
    >
      {buckets.map((value, index) => (
        <span key={index} className={cn("rounded-[2px]", HEAT_CLASS[heatLevel(value, max)])} />
      ))}
    </div>
  )
}

/** The five most frequent alarms of the pilot stacker over 24 h. Refreshes every 30 s while the tab is visible. */
export function TopAlarms({ stacker, initial }: { stacker: number; initial: TopAlarm[] }) {
  const alarms = usePolledJson(`/api/rca/alarms/top?stacker=${stacker}&hours=${HOURS}&limit=5&buckets=24`, initial)

  return (
    <Card>
      <CardHeader>
        <CardTitle>{plantCopy.overview.topAlarmsTitle}</CardTitle>
        <CardDescription>{plantCopy.overview.topAlarmsHint.replace("{stacker}", stackerNumber(stacker))}</CardDescription>
      </CardHeader>
      <CardContent>
        {alarms.length === 0 ? (
          <p className="text-sm text-muted-foreground">{plantCopy.overview.noAlarms}</p>
        ) : (
          <ol className="divide-y">
            {alarms.map((alarm) => (
              <li
                key={`${alarm.alert_number}|${alarm.station}`}
                className="grid grid-cols-[3rem_1fr_auto] items-center gap-x-3 gap-y-2 py-3 first:pt-0 last:pb-0 sm:grid-cols-[3rem_1fr_9rem_3rem]"
              >
                <span className="font-mono text-xs text-muted-foreground tabular-nums">{alarm.alert_number}</span>
                <span className="min-w-0 text-sm">
                  <span className="block truncate font-medium">{alarm.station}</span>
                  <span className="block text-muted-foreground">{alarm.text}</span>
                </span>
                <span className="order-last col-span-3 sm:order-none sm:col-span-1">
                  <HeatStrip buckets={alarm.buckets} />
                </span>
                <span className="text-right text-sm font-semibold tabular-nums">{alarm.count.toLocaleString("en-GB")}</span>
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  )
}
