import Link from "next/link"

import { buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { plantCopy } from "@/lib/rca/copy"
import type { Anomaly } from "@/lib/rca/incidents"
import { formatUtcTime } from "@/lib/rca/status"
import { TRENDS_PATH, selectionKey, stackerPath, stationCode, trendsQuery } from "@/lib/rca/trends"

const copy = plantCopy.incidents.detail

/** The anomalies that overlap the incident's window, each linking to the trends page on its tag and the same window. */
export function IncidentAnomalies({ anomalies, windowStart, windowEnd }: { anomalies: Anomaly[]; windowStart: string; windowEnd: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{copy.anomaliesTitle}</CardTitle>
      </CardHeader>
      <CardContent>
        {anomalies.length === 0 ? (
          <p className="text-sm text-muted-foreground">{copy.anomaliesEmpty}</p>
        ) : (
          <ul className="divide-y">
            {anomalies.map((anomaly) => {
              const href = `${TRENDS_PATH}?${trendsQuery({
                asset: stackerPath(anomaly.stacker),
                keys: [selectionKey(anomaly.asset_path, anomaly.tag)],
                from: windowStart,
                to: windowEnd,
              })}`
              return (
                <li key={anomaly.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2 text-sm">
                  <div className="min-w-0">
                    <p className="font-medium break-words">
                      {stationCode(anomaly.asset_path)} · {anomaly.tag} {copy.anomalyDirection[anomaly.direction]}
                    </p>
                    <p className="text-muted-foreground tabular-nums">
                      {formatUtcTime(anomaly.started_at)} · {copy.peakLabel} {Number(anomaly.peak.toPrecision(4))} · {copy.scoreLabel} {anomaly.score.toFixed(1)}
                    </p>
                  </div>
                  <Link href={href} className={buttonVariants({ variant: "outline", size: "sm", className: "min-h-11 sm:min-h-0" })}>
                    {copy.openInTrends}
                  </Link>
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
