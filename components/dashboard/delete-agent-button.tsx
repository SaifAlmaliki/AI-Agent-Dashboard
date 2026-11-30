"use client";

import { useState, useTransition } from "react";
import { usePathname, useRouter } from "next/navigation";
import { LoaderCircle, Trash2 } from "lucide-react";
import { deleteAgentAction } from "@/app/dashboard/actions";
import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { SidebarMenuAction } from "@/components/ui/sidebar";

/** Where the control sits. The confirm step and the delete are the same in every place. */
export type DeleteAgentPlacement = "sidebar" | "toolbar" | "panel";

/**
 * Deletes an agent after a confirm. The sidebar shows an icon on the row, the chat bar a button,
 * and the details panel a short explanation. Leaving the agent's own page goes to the dashboard.
 */
export function DeleteAgentButton({
  agent,
  placement,
}: {
  agent: { id: string; name: string };
  placement: DeleteAgentPlacement;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string>();
  const [pending, startTransition] = useTransition();

  function ask() {
    setError(undefined);
    setOpen(true);
  }

  function confirm() {
    startTransition(async () => {
      const result = await deleteAgentAction(agent.id);
      if (result.error) {
        setError(result.error);
        return;
      }
      setOpen(false);
      if (pathname === `/dashboard/agents/${agent.id}`) router.replace("/dashboard");
      else router.refresh();
    });
  }

  return (
    <>
      {placement === "sidebar" && (
        <SidebarMenuAction
          showOnHover
          aria-label={`Delete ${agent.name}`}
          title={`Delete ${agent.name}`}
          className="top-3.5 z-10 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
          disabled={pending}
          onClick={(event) => {
            event.preventDefault();
            event.stopPropagation();
            ask();
          }}
        >
          <Trash2 />
        </SidebarMenuAction>
      )}
      {placement === "toolbar" && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-destructive hover:bg-destructive/10 hover:text-destructive"
          aria-label={`Delete ${agent.name}`}
          title={`Delete ${agent.name}`}
          disabled={pending}
          onClick={ask}
        >
          <Trash2 />
          <span className="hidden sm:inline">Delete</span>
        </Button>
      )}
      {placement === "panel" && (
        <section className="rounded-xl border border-destructive/25 bg-destructive/5 p-4">
          <h3 className="text-sm font-semibold">Delete this agent</h3>
          <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
            {`${agent.name} will be removed, along with its chat, widgets, schedules, background tasks and saved browser logins. Token usage already recorded stays in your usage report.`}
          </p>
          <Button type="button" variant="destructive" className="mt-3" disabled={pending} onClick={ask}>
            <Trash2 />
            Delete agent
          </Button>
        </section>
      )}

      <AlertDialog open={open} onOpenChange={(next) => !pending && setOpen(next)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{`Delete ${agent.name}?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {`This removes ${agent.name}, its chat, widgets, schedules, background tasks and saved browser logins. Token usage already recorded stays in your usage report.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={pending}>Keep it</AlertDialogCancel>
            <AlertDialogAction variant="destructive" disabled={pending} onClick={confirm}>
              {pending && <LoaderCircle aria-hidden className="animate-spin" />}
              {pending ? "Deleting…" : "Delete"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
