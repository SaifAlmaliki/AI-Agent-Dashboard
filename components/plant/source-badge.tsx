import { Badge, badgeVariants } from "@/components/ui/badge"
import { plantCopy } from "@/lib/rca/copy"
import type { RcaMeta } from "@/lib/rca/client"
import { cn } from "@/lib/utils"

/** Says where the data comes from: the live plant, or a replayed day. Replay must never look like live. */
export function SourceBadge({ meta }: { meta: Pick<RcaMeta, "source_mode" | "now"> }) {
  const live = meta.source_mode === "live"
  return (
    <span className={cn(badgeVariants({ variant: "outline" }), "h-7 gap-2 px-3 text-sm")}>
      {live ? (
        <span aria-hidden="true" className="relative flex size-2">
          <span className="absolute inline-flex size-full rounded-full bg-status-running opacity-60 motion-safe:animate-ping" />
          <span className="relative inline-flex size-2 rounded-full bg-status-running" />
        </span>
      ) : null}
      {live ? plantCopy.badges.live : plantCopy.replayLabel(meta.now)}
    </span>
  )
}

/** Marks an incident that was recorded from a replayed day, in the list and on its page. Nothing for a live one. */
export function IncidentSourceBadge({ source }: { source: "live" | "replay" }) {
  return source === "replay" ? <Badge variant="outline">{plantCopy.incidents.replay}</Badge> : null
}
