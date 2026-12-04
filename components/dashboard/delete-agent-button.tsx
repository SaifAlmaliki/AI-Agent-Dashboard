"use client";

import { useState, useTransition, type ReactElement } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Ellipsis, LoaderCircle, Trash2 } from "lucide-react";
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SidebarMenuAction } from "@/components/ui/sidebar";

/** Where the control sits. The confirm step and the delete are the same in every place. */
export type DeleteAgentPlacement = "sidebar" | "toolbar" | "panel";

/**
 * Deletes an agent from a three-dot menu, then a confirm. The sidebar dots appear on row hover.
 * The dialog explains what is removed. Leaving the agent's own page goes to the dashboard.
 */

function AgentActionsMenu({
  name,
  pending,
  onDelete,
  trigger,
  side = "bottom",
}: {
  name: string;
  pending: boolean;
  onDelete: () => void;
  trigger: ReactElement;
  side?: "bottom" | "right";
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger disabled={pending} aria-label={`Actions for ${name}`} render={trigger}>
        <Ellipsis />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" side={side} className="w-40">
        <DropdownMenuItem variant="destructive" disabled={pending} onClick={onDelete}>
          <Trash2 />
          Delete
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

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
        <AgentActionsMenu
          name={agent.name}
          pending={pending}
          onDelete={ask}
          side="right"
          trigger={
            <SidebarMenuAction
              showOnHover
              title={`Actions for ${agent.name}`}
              className="top-3.5 z-10 text-muted-foreground data-popup-open:opacity-100"
            />
          }
        />
      )}
      {placement === "toolbar" && (
        <AgentActionsMenu
          name={agent.name}
          pending={pending}
          onDelete={ask}
          trigger={
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              title={`Actions for ${agent.name}`}
              className="text-muted-foreground/70"
            />
          }
        />
      )}
      {placement === "panel" && (
        <div className="flex justify-end">
          <AgentActionsMenu
            name={agent.name}
            pending={pending}
            onDelete={ask}
            trigger={
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                title={`Actions for ${agent.name}`}
                className="text-muted-foreground/60"
              />
            }
          />
        </div>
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
