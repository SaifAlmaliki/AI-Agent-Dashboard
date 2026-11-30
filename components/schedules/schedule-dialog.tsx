"use client";

import { useState } from "react";
import { CircleAlert, LoaderCircle } from "lucide-react";
import { notifyWidgetsChanged, saveSchedule, saveWidgetSchedule, type ScheduleDraft } from "@/components/schedules/api";
import { draftProblem, ScheduleFields } from "@/components/schedules/schedule-fields";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { hasPermissions, NO_PERMISSIONS } from "@/lib/schedules/permissions";
import type { ScheduleRule, TaskScheduleView } from "@/lib/schedules/rule";

/** The form inside a dialog. The form's state starts fresh each time it opens, so it never shows values from before a change made elsewhere. */
function FormDialog({ open, onOpenChange, title, description, children }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; description: string; children: React.ReactNode }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90svh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {open && children}
      </DialogContent>
    </Dialog>
  );
}

function Footer({ onCancel, saving, blocked, error }: { onCancel: () => void; saving: boolean; blocked: boolean; error?: string }) {
  return (
    <>
      {error && (
        <p role="alert" className="flex items-start gap-1.5 text-xs text-destructive">
          <CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />
          {error}
        </p>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" disabled={saving} onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" disabled={saving || blocked}>
          {saving && <LoaderCircle aria-hidden className="animate-spin" />}
          {saving ? "Saving…" : "Save"}
        </Button>
      </DialogFooter>
    </>
  );
}

export type EditableWidgetSchedule = { id: string; title: string; rule: ScheduleRule; timezone: string; enabled: boolean };

/** When a widget updates. Reached from the widget's own menu and from the Scheduling panel. */
export function WidgetScheduleDialog({ widget, open, onOpenChange, onSaved }: { widget: EditableWidgetSchedule; open: boolean; onOpenChange: (open: boolean) => void; onSaved?: () => void }) {
  return (
    <FormDialog open={open} onOpenChange={onOpenChange} title={`Update schedule: ${widget.title}`} description="When this widget fetches new data. Each update is a paid agent run.">
      <WidgetScheduleForm widget={widget} onClose={() => onOpenChange(false)} onSaved={onSaved} />
    </FormDialog>
  );
}

function WidgetScheduleForm({ widget, onClose, onSaved }: { widget: EditableWidgetSchedule; onClose: () => void; onSaved?: () => void }) {
  const [draft, setDraft] = useState<ScheduleDraft>({ title: widget.title, brief: "", rule: widget.rule, timezone: widget.timezone, useBrowser: true, widgetId: null, permissions: NO_PERMISSIONS });
  const [enabled, setEnabled] = useState(widget.enabled);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const blocked = !!draftProblem(draft, widget.id, { isTask: false });

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (event) => {
        event.preventDefault();
        if (blocked || saving) return;
        setSaving(true);
        setError(undefined);
        const result = await saveWidgetSchedule(widget.id, { rule: draft.rule, timezone: draft.timezone, enabled });
        setSaving(false);
        if (!result.ok) {
          setError(result.message);
          return;
        }
        notifyWidgetsChanged();
        onSaved?.();
        onClose();
      }}
    >
      <ScheduleFields value={draft} onChange={setDraft} seed={widget.id} isTask={false} disabled={saving} paused={!enabled} />
      <div className="flex items-center justify-between gap-3">
        <Label htmlFor={`updates-on-${widget.id}`}>Automatic updates</Label>
        <Switch id={`updates-on-${widget.id}`} disabled={saving} checked={enabled} onCheckedChange={setEnabled} />
      </div>
      <Footer onCancel={onClose} saving={saving} blocked={blocked} error={error} />
    </form>
  );
}

/** Edits a scheduled task. */
export function TaskScheduleDialog({ schedule, widgets, open, onOpenChange, onSaved }: { schedule: TaskScheduleView; widgets: { id: string; title: string }[]; open: boolean; onOpenChange: (open: boolean) => void; onSaved: () => void }) {
  return (
    <FormDialog open={open} onOpenChange={onOpenChange} title={`Edit ${schedule.title}`} description={hasPermissions(schedule.permissions) ? "Each run happens with nobody watching. It does only what's switched on below. An action you switch off can only come back by asking the agent." : "Each run happens with nobody watching. It can look things up and report back, but it won't send, post, buy or change anything."}>
      <TaskScheduleForm schedule={schedule} widgets={widgets} onClose={() => onOpenChange(false)} onSaved={onSaved} />
    </FormDialog>
  );
}

function TaskScheduleForm({ schedule, widgets, onClose, onSaved }: { schedule: TaskScheduleView; widgets: { id: string; title: string }[]; onClose: () => void; onSaved: () => void }) {
  const [draft, setDraft] = useState<ScheduleDraft>({ title: schedule.title, brief: schedule.brief, rule: schedule.rule, timezone: schedule.timezone, useBrowser: schedule.useBrowser, widgetId: schedule.widgetId, permissions: schedule.permissions });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const blocked = !!draftProblem(draft, schedule.id, { isTask: true });

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (event) => {
        event.preventDefault();
        if (blocked || saving) return;
        setSaving(true);
        setError(undefined);
        const result = await saveSchedule(schedule.id, draft);
        setSaving(false);
        if (!result.ok) {
          setError(result.message);
          return;
        }
        onSaved();
        onClose();
      }}
    >
      <ScheduleFields value={draft} onChange={setDraft} seed={schedule.id} isTask widgets={widgets} disabled={saving} offered={schedule.permissions} />
      <Footer onCancel={onClose} saving={saving} blocked={blocked} error={error} />
    </form>
  );
}
