import { Lock } from "lucide-react"

import { badgeVariants } from "@/components/ui/badge"
import { plantCopy } from "@/lib/rca/copy"
import { cn } from "@/lib/utils"

export function ReadonlyBadge() {
  return (
    <span className={cn(badgeVariants({ variant: "secondary" }), "h-7 gap-2 px-3 text-sm")}>
      <Lock aria-hidden="true" />
      {plantCopy.badges.readOnly}
    </span>
  )
}
