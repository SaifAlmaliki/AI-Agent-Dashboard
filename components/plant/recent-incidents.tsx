import Link from "next/link"

import { IncidentStatusBadge } from "@/components/plant/incident-status-badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import type { AuthUser } from "@/lib/auth/users"
import { getIncidents } from "@/lib/rca/client"
import { plantCopy } from "@/lib/rca/copy"
import { formatDuration, incidentHref, INCIDENT_HISTORY_HOURS } from "@/lib/rca/incidents"
import { formatUtcTime } from "@/lib/rca/status"

const LIMIT = 5

/** Shown while `RecentIncidents` loads, so the page doesn't wait for the incident request. */
export function RecentIncidentsSkeleton() {
  return (
    <Card aria-busy="true">
      <CardHeader>
        <CardTitle>{plantCopy.incidents.recentTitle}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {Array.from({ length: LIMIT }, (_, index) => (
          <Skeleton key={index} className="h-11 w-full" />
        ))}
      </CardContent>
    </Card>
  )
}

/** The stacker's five latest incidents of the last 30 days. A failed request only affects this card, not the page. */
export async function RecentIncidents({ user, stacker }: { user: Pick<AuthUser, "id" | "name" | "role">; stacker: number }) {
  const result = await getIncidents(user, { stacker, hours: INCIDENT_HISTORY_HOURS, limit: LIMIT })

  return (
    <Card>
      <CardHeader>
        <CardTitle>{plantCopy.incidents.recentTitle}</CardTitle>
      </CardHeader>
      <CardContent>
        {!result.ok ? (
          <p className="text-sm text-muted-foreground">{plantCopy.incidents.loadError}</p>
        ) : result.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">{plantCopy.incidents.recentEmpty}</p>
        ) : (
          <ul className="divide-y">
            {result.data.map((incident) => (
              <li key={incident.id}>
                <Link
                  href={incidentHref(incident.id)}
                  className="grid min-h-11 gap-1 rounded-md py-3 outline-none hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring"
                >
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <IncidentStatusBadge status={incident.status} />
                    <span className="text-sm text-muted-foreground tabular-nums">{formatUtcTime(incident.started_at)}</span>
                    <span className="text-sm text-muted-foreground tabular-nums">
                      {plantCopy.incidents.downtime} {formatDuration(incident.downtime_s)}
                    </span>
                  </span>
                  <span className="text-sm font-medium">{incident.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
