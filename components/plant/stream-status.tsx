import { LogIn, Wifi, WifiOff } from "lucide-react"

import { plantCopy } from "@/lib/rca/copy"
import type { StreamHealth } from "@/lib/rca/stream"
import { cn } from "@/lib/utils"

const ICONS = { connected: Wifi, reconnecting: WifiOff, "signed-out": LogIn } as const

const TEXT: Record<StreamHealth, string> = {
  connected: plantCopy.stream.connected,
  reconnecting: plantCopy.stream.reconnecting,
  "signed-out": plantCopy.stream.signedOut,
}

/** Whether the live socket is up. Icon and text, never colour alone; `note` explains why tiles show "No data". */
export function StreamStatus({ health, note, className }: { health: StreamHealth; note?: string; className?: string }) {
  const Icon = ICONS[health]
  return (
    <div role="status" className={cn("text-xs text-muted-foreground", className)}>
      <p className={cn("flex items-center gap-1.5", health !== "connected" && "font-medium text-foreground")}>
        <Icon aria-hidden="true" className="size-3.5" />
        {TEXT[health]}
      </p>
      {note ? <p className="mt-1">{note}</p> : null}
    </div>
  )
}
