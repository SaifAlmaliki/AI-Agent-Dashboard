import { CircleDashed, Pause, Play, Square, type LucideIcon } from "lucide-react"

import { STATUS_META, type StackerStatus, type StatusIconKey } from "@/lib/rca/status"

const ICONS: Record<StatusIconKey, LucideIcon> = {
  play: Play,
  square: Square,
  pause: Pause,
  "circle-dashed": CircleDashed,
}

/** The status's shape icon. Decorative: pair it with the status label, which is the accessible text. */
export function StatusIcon({ status, className }: { status: StackerStatus; className?: string }) {
  const Icon = ICONS[STATUS_META[status].icon]
  return <Icon aria-hidden="true" className={className} />
}
