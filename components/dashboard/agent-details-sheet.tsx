"use client";

import type { ReactNode } from "react";
import { PanelRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";

/** Below `lg` the agent panel doesn't fit beside the chat, so it opens as a sheet. */
export function AgentDetailsSheet({ children }: { children: ReactNode }) {
  return (
    <Sheet>
      <SheetTrigger render={<Button variant="ghost" size="sm" className="text-muted-foreground" />}>
        <PanelRight />
        Agent details
      </SheetTrigger>
      <SheetContent className="gap-0 overflow-y-auto data-[side=right]:w-full">
        <SheetTitle className="sr-only">Agent details</SheetTitle>
        {children}
      </SheetContent>
    </Sheet>
  );
}
