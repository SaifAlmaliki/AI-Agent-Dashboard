import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";

/** Titled block in the agent panel. `action` sits at the end of the title row. */
export function AgentPanelSection({
  title,
  sample,
  action,
  children,
}: {
  title: string;
  sample?: boolean;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section>
      <div className="mb-2 flex h-6 items-center gap-2">
        <h3 className="mr-auto text-sm font-semibold">{title}</h3>
        {sample && (
          <Badge variant="secondary" className="font-normal text-muted-foreground">
            Sample
          </Badge>
        )}
        {action}
      </div>
      {children}
    </section>
  );
}
