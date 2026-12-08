"use client"

import * as React from "react"
import Link from "next/link"
import { OctagonAlert } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { buttonVariants } from "@/components/ui/button"
import { useRcaStream } from "@/hooks/use-rca-stream"
import { useSourceNow } from "@/hooks/use-source-now"
import { plantCopy, stopSummary } from "@/lib/rca/copy"
import { bannerIncidents, formatDuration, upsertIncident, type Incident } from "@/lib/rca/incidents"

/**
 * One alert per stop that is still running. Starts from the server's open incidents and follows `incident` frames on
 * the stream, so a banner appears when a stop reaches 30 s and goes when it ends or is dismissed. The duration is
 * measured on the source clock and re-rendered every 5 s.
 */
export function PriorityStopBanner({ initial, serverNow }: { initial: Incident[]; serverNow: string }) {
  const stream = useRcaStream({ assets: [] })
  const [incidents, setIncidents] = React.useState(initial)
  const now = useSourceNow(serverNow, stream.states.values())

  const { subscribe } = stream
  React.useEffect(
    () =>
      subscribe((msg) => {
        if (msg.type === "incident") setIncidents((list) => upsertIncident(list, msg.item))
      }),
    [subscribe],
  )

  const running = bannerIncidents(incidents)
  if (running.length === 0) return null

  return (
    <div className="space-y-3">
      {running.map((incident) => (
        <Alert key={incident.id} variant="destructive">
          <OctagonAlert aria-hidden="true" />
          <AlertTitle className="font-semibold tracking-wide">{plantCopy.banner.title}</AlertTitle>
          <AlertDescription className="text-destructive/90">
            <p className="font-medium tabular-nums">
              {stopSummary(incident.stacker, formatDuration((now - Date.parse(incident.started_at)) / 1000), incident.manual)}
            </p>
            <p>{incident.title}</p>
            <Link
              href={`/dashboard/plant/incidents/${incident.id}`}
              className={buttonVariants({ variant: "outline", size: "sm", className: "mt-3 min-h-11" })}
            >
              {plantCopy.banner.investigate}
            </Link>
          </AlertDescription>
        </Alert>
      ))}
    </div>
  )
}
