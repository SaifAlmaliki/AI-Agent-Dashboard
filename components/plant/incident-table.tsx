"use client"

import Link from "next/link"

import { IncidentStatusBadge } from "@/components/plant/incident-status-badge"
import { usePlantMeta } from "@/components/plant/plant-meta-provider"
import { StreamStatus } from "@/components/plant/stream-status"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useIncidentList } from "@/hooks/use-incident-list"
import { useRcaStream } from "@/hooks/use-rca-stream"
import { useSourceNow } from "@/hooks/use-source-now"
import { plantCopy, stackerNumber } from "@/lib/rca/copy"
import { formatDuration, type Incident, type IncidentQuery } from "@/lib/rca/incidents"
import { formatUtcTime } from "@/lib/rca/status"
import { streamHealth } from "@/lib/rca/stream"

const copy = plantCopy.incidents

/**
 * The incidents for `query`, newest first, kept current from the stream (see `useIncidentList`). Each row's start time is
 * a real link to the incident, so the row is reachable with the keyboard. Remount it (`key`) when the filter changes.
 * Needs a `PlantMetaProvider` above it.
 */
export function IncidentTable({ initial, query }: { initial: Incident[]; query: IncidentQuery }) {
  const { meta } = usePlantMeta()
  const stream = useRcaStream({ assets: [] })
  const now = useSourceNow(meta.now, stream.states.values(), meta.source_mode)
  const incidents = useIncidentList(initial, query, stream.subscribe, now)

  return (
    <div className="space-y-3">
      <StreamStatus health={streamHealth(stream)} />
      {incidents.length === 0 ? (
        <p className="rounded-xl border bg-card py-10 text-center text-sm text-muted-foreground">{copy.empty}</p>
      ) : (
        <div className="rounded-xl border bg-card">
          <Table>
            <TableCaption className="sr-only">{copy.tableLabel}</TableCaption>
            <TableHeader>
              <TableRow>
                <TableHead>{copy.columns.status}</TableHead>
                <TableHead>{copy.columns.stacker}</TableHead>
                <TableHead>{copy.started}</TableHead>
                <TableHead>{copy.downtime}</TableHead>
                <TableHead>{copy.columns.stops}</TableHead>
                <TableHead>{copy.columns.firstAlarm}</TableHead>
                <TableHead>{copy.columns.mode}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {incidents.map((incident) => (
                <TableRow key={incident.id}>
                  <TableCell>
                    <span className="flex items-center gap-2">
                      <IncidentStatusBadge status={incident.status} />
                      {incident.source === "replay" ? <Badge variant="outline">{copy.replay}</Badge> : null}
                    </span>
                  </TableCell>
                  <TableCell className="tabular-nums">{stackerNumber(incident.stacker)}</TableCell>
                  <TableCell className="tabular-nums">
                    <Link
                      href={`/dashboard/plant/incidents/${incident.id}`}
                      className="inline-flex min-h-11 items-center rounded-sm font-medium underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring"
                    >
                      {formatUtcTime(incident.started_at)}
                    </Link>
                  </TableCell>
                  <TableCell className="tabular-nums">{formatDuration(incident.downtime_s)}</TableCell>
                  <TableCell className="tabular-nums">{incident.stop_count}</TableCell>
                  <TableCell>
                    <span className="block max-w-[24rem] truncate" title={incident.title}>
                      {incident.title}
                    </span>
                  </TableCell>
                  <TableCell>{incident.manual ? plantCopy.banner.manual : copy.noMode}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}
