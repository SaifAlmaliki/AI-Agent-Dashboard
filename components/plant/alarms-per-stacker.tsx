"use client"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { usePolledJson } from "@/hooks/use-polled-json"
import type { components } from "@/lib/rca/api-types"
import { plantCopy } from "@/lib/rca/copy"

type StackerAlarmCount = components["schemas"]["StackerAlarmCount"]

const HOURS = 24
const TOP = 8
const URL = `/api/rca/alarms/per-stacker?hours=${HOURS}`

function pad(n: number) {
  return String(n).padStart(2, "0")
}

/** Horizontal bars of the eight stackers with the most alarm reports. Refreshes every 30 s while the tab is visible. */
export function AlarmsPerStacker({ initial }: { initial: StackerAlarmCount[] }) {
  const counts = usePolledJson(URL, initial)
  const total = counts.reduce((sum, row) => sum + row.count, 0)
  const rows = counts
    .filter((row) => row.count > 0)
    .sort((a, b) => b.count - a.count || a.stacker - b.stacker)
    .slice(0, TOP)
  const max = rows[0]?.count ?? 0

  return (
    <Card>
      <CardHeader>
        <CardTitle>{plantCopy.overview.alarmsPerStackerTitle}</CardTitle>
        <CardDescription>{plantCopy.overview.alarmsPerStackerHint}</CardDescription>
        <p className="mt-1 flex items-baseline gap-2">
          <span className="text-3xl font-semibold tabular-nums">{total.toLocaleString("en-GB")}</span>
          <span className="text-sm text-muted-foreground">{plantCopy.overview.alarmsTotal}</span>
        </p>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">{plantCopy.overview.noAlarms}</p>
        ) : (
          <ul className="space-y-2">
            {rows.map((row) => (
              <li key={row.stacker} className="grid grid-cols-[4.5rem_1fr_3.5rem] items-center gap-3 text-sm">
                <span className="text-muted-foreground">Stacker {pad(row.stacker)}</span>
                <span aria-hidden="true" className="h-3 rounded-full bg-muted">
                  <span className="block h-full rounded-full bg-primary" style={{ width: `${(row.count / max) * 100}%` }} />
                </span>
                <span className="text-right font-semibold tabular-nums">{row.count.toLocaleString("en-GB")}</span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
