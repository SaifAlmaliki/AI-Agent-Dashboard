import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { plantCopy } from "@/lib/rca/copy"
import { formatDuration, type Stop } from "@/lib/rca/incidents"
import { formatUtcTime } from "@/lib/rca/status"

const copy = plantCopy.incidents.detail

function notes(stop: Stop): string {
  return [
    stop.manual ? copy.stopNotes.manual : null,
    stop.dataGap ? copy.stopNotes.dataGap : null,
    stop.short ? copy.stopNotes.short : null,
  ]
    .filter(Boolean)
    .join(", ")
}

/** The stops that make up an incident, oldest first. A stop with no end is still running. */
export function IncidentStopsTable({ stops }: { stops: Stop[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{copy.stopsTitle}</CardTitle>
      </CardHeader>
      <CardContent>
        {stops.length === 0 ? (
          <p className="text-sm text-muted-foreground">{copy.stopsEmpty}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{copy.stopColumns.started}</TableHead>
                <TableHead>{copy.stopColumns.ended}</TableHead>
                <TableHead>{copy.stopColumns.duration}</TableHead>
                <TableHead>{copy.stopColumns.firstAlarm}</TableHead>
                <TableHead>{copy.stopColumns.alarms}</TableHead>
                <TableHead>{copy.stopColumns.notes}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {stops.map((stop) => (
                <TableRow key={stop.id}>
                  <TableCell className="tabular-nums">{formatUtcTime(stop.startedAt)}</TableCell>
                  <TableCell className="tabular-nums">{stop.endedAt ? formatUtcTime(stop.endedAt) : copy.stillRunning}</TableCell>
                  <TableCell className="tabular-nums">{stop.durationS == null ? copy.none : formatDuration(stop.durationS)}</TableCell>
                  <TableCell className="max-w-[24rem] whitespace-normal">{stop.firstAlarm || copy.none}</TableCell>
                  <TableCell className="tabular-nums">{stop.alarmCount}</TableCell>
                  <TableCell>{notes(stop) || copy.none}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
