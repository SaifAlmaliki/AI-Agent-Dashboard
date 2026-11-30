"use client";

import { useState } from "react";
import Link from "next/link";
import { Bot, CalendarClock, Copy, Ellipsis, Lock, LockOpen, Paintbrush, RefreshCw, Sparkles, Trash2 } from "lucide-react";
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
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { WidgetScheduleDialog } from "@/components/schedules/schedule-dialog";
import { WidgetEditDialog } from "@/components/widgets/widget-edit-dialog";
import { WidgetFace } from "@/components/widgets/widget-face";
import { ruleFrequency } from "@/lib/schedules/rule";
import { cn } from "@/lib/utils";
import type { WidgetAppearance } from "@/lib/widgets/appearance";
import { isWidgetSize, WIDGET_SIZE_LABELS, WIDGET_SIZES, type WidgetRecord, type WidgetSize } from "@/lib/widgets/spec";
import { widgetSkin } from "@/lib/widgets/themes";

export type WidgetActions = {
  setSize: (id: string, size: WidgetSize) => void;
  remove: (id: string) => void;
  refresh: (id: string) => void;
  /** Asks the widget's agent for a change. */
  edit: (widget: WidgetRecord, request: string) => void;
  /** Dashboard only: the customize drawer, copying, and locking in place. */
  customize?: (widget: WidgetRecord) => void;
  duplicate?: (widget: WidgetRecord) => void;
  setLocked?: (widget: WidgetRecord, locked: boolean) => void;
};

/** A live widget with its menu. `shownSize` is how it's drawn here, which the chat's strip keeps shorter than its saved size. */
export function WidgetCard({
  widget,
  shownSize,
  actions,
  sizeNote,
  showAgentLink,
  appearance,
}: {
  widget: WidgetRecord;
  shownSize?: WidgetSize;
  actions: WidgetActions;
  sizeNote?: Partial<Record<WidgetSize, string>>;
  showAgentLink?: boolean;
  /** Shown instead of the saved appearance, while the customize drawer previews a change. */
  appearance?: WidgetAppearance;
}) {
  const [confirming, setConfirming] = useState(false);
  const [editing, setEditing] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const { design, data, title } = widget;
  const size = shownSize ?? widget.size;
  const { hover } = widgetSkin(design.style, design.theme);

  const menu = (
    <DropdownMenu>
      <DropdownMenuTrigger aria-label={`Options for ${title}`} className={cn("flex size-7 shrink-0 items-center justify-center rounded-lg transition-colors outline-none focus-visible:ring-2 focus-visible:ring-current", hover)}>
        <Ellipsis aria-hidden className="size-4" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuGroup>
          <DropdownMenuLabel>{widget.locked && actions.setLocked ? "Size (unlock to change)" : "Size"}</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={widget.size} onValueChange={(value) => isWidgetSize(value) && actions.setSize(widget.id, value)}>
            {WIDGET_SIZES.map((option) => (
              <DropdownMenuRadioItem key={option} value={option} closeOnClick disabled={widget.locked && !!actions.setLocked}>
                {WIDGET_SIZE_LABELS[option]}
                {sizeNote?.[option] && <span className="ml-1 text-xs text-muted-foreground">{sizeNote[option]}</span>}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        {actions.customize && (
          <DropdownMenuItem onClick={() => actions.customize!(widget)}>
            <Paintbrush />
            Customize
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onClick={() => setEditing(true)}>
          <Sparkles />
          Edit with AI
        </DropdownMenuItem>
        {actions.duplicate && (
          <DropdownMenuItem onClick={() => actions.duplicate!(widget)}>
            <Copy />
            Duplicate
          </DropdownMenuItem>
        )}
        {actions.setLocked && (
          <DropdownMenuItem onClick={() => actions.setLocked!(widget, !widget.locked)}>
            {widget.locked ? <LockOpen /> : <Lock />}
            {widget.locked ? "Unlock" : "Lock in place"}
          </DropdownMenuItem>
        )}
        {widget.schedule && (
          <>
            <DropdownMenuItem disabled={widget.refreshing} onClick={() => actions.refresh(widget.id)}>
              <RefreshCw />
              Update now
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => setScheduling(true)}>
              <CalendarClock />
              Update schedule
            </DropdownMenuItem>
          </>
        )}
        {showAgentLink && (
          <DropdownMenuItem render={<Link href={`/dashboard/agents/${widget.agentId}`} />}>
            <Bot />
            Open agent
          </DropdownMenuItem>
        )}
        <DropdownMenuItem variant="destructive" onClick={() => setConfirming(true)}>
          <Trash2 />
          Delete
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  return (
    <>
      <WidgetFace
        title={title}
        look={design}
        data={data}
        size={size}
        status={{ updatedAt: widget.dataUpdatedAt, frequency: widget.schedule ? (widget.scheduleEnabled ? ruleFrequency(widget.schedule) : "Updates paused") : null, paused: !!widget.schedule && !widget.scheduleEnabled, refreshing: widget.refreshing, error: widget.syncError }}
        appearance={appearance ?? widget.appearance}
        action={
          <>
            {widget.locked && actions.setLocked && (
              <span title="Locked in place" className="flex shrink-0 items-center opacity-80">
                <Lock aria-hidden className="size-3" />
                <span className="sr-only">Locked</span>
              </span>
            )}
            {menu}
          </>
        }
      />
      <WidgetEditDialog title={title} open={editing} onOpenChange={setEditing} onSubmit={(request) => actions.edit(widget, request)} />
      {widget.schedule && <WidgetScheduleDialog open={scheduling} onOpenChange={setScheduling} widget={{ id: widget.id, title, rule: widget.schedule, timezone: widget.timezone, enabled: widget.scheduleEnabled }} />}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this widget?</AlertDialogTitle>
            <AlertDialogDescription>
              {`"${title}" will be removed from your dashboard and this chat.`}
              {widget.schedule ? " Its scheduled updates will stop too." : ""}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => actions.remove(widget.id)}>
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
