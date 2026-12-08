import { Ban, CircleAlert, CircleCheck, type LucideIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { plantCopy } from "@/lib/rca/copy"
import { INCIDENT_STATUS_META, type IncidentIconKey, type IncidentStatus } from "@/lib/rca/incidents"

const ICONS: Record<IncidentIconKey, LucideIcon> = {
  "circle-alert": CircleAlert,
  "circle-check": CircleCheck,
  ban: Ban,
}

const VARIANTS = { open: "destructive", resolved: "secondary", dismissed: "outline" } as const satisfies Record<
  IncidentStatus,
  "destructive" | "secondary" | "outline"
>

/** Open / Resolved / Dismissed as icon + text, so the state never depends on colour alone. */
export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  const meta = INCIDENT_STATUS_META[status]
  const Icon = ICONS[meta.icon]
  return (
    <Badge variant={VARIANTS[status]}>
      <Icon aria-hidden="true" />
      {plantCopy.incidents.statuses[status]}
    </Badge>
  )
}
