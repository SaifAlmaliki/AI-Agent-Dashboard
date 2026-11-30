"use client";

import { useState } from "react";
import { CalendarCheck, CircleAlert, LoaderCircle, PauseCircle, X } from "lucide-react";
import { CardFrame } from "@/components/dashboard/chat-cards";
import { confirmSchedule, declineSchedule, notifyWidgetsChanged, saveWidgetSchedule, type ScheduleDraft } from "@/components/schedules/api";
import { draftProblem, ScheduleFields } from "@/components/schedules/schedule-fields";
import { Button } from "@/components/ui/button";
import { hasPermissions, NO_PERMISSIONS } from "@/lib/schedules/permissions";
import { describeRule, type ScheduleProposal, type ScheduleProposalOutcome } from "@/lib/schedules/rule";

type Phase = "open" | "saving" | "confirmed" | "paused" | "declined" | "gone";

const phaseFrom = (outcome?: ScheduleProposalOutcome): Phase => (outcome?.status === "confirmed" ? "confirmed" : outcome?.status === "declined" ? "declined" : outcome?.status === "gone" ? "gone" : "open");

/**
 * The agent's suggested schedule as a form with the details filled in. The agent can't get past this: only Confirm
 * here creates a task or changes a widget's updates, and the user can change anything first.
 */
export function ScheduleCard({ proposal, outcome, past, widgets, onScheduled }: { proposal: ScheduleProposal; outcome?: ScheduleProposalOutcome; past?: boolean; widgets: { id: string; title: string }[]; onScheduled: (message: string) => void }) {
  const isTask = proposal.target === "task";
  const offered = proposal.permissions ?? NO_PERMISSIONS;
  const [phase, setPhase] = useState<Phase>(() => phaseFrom(outcome));
  const [error, setError] = useState<string>();
  const [draft, setDraft] = useState<ScheduleDraft>({ title: proposal.title, brief: proposal.brief ?? "", rule: proposal.rule, timezone: proposal.timezone, useBrowser: proposal.useBrowser, widgetId: isTask ? proposal.widgetId : null, permissions: offered });

  const manage = "You can pause or change it anytime under Scheduling in this agent's panel.";
  if (phase === "gone") return <CardFrame title={`Schedule for ${proposal.title}`} subtitle="This expired before it was confirmed. Ask the agent to set it up again." tone="muted" />;
  if (phase === "declined") return <CardFrame title={`Didn't schedule ${proposal.title}`} tone="muted" />;
  if (phase === "paused") return <CardFrame title={`Paused updates for ${proposal.title}`} subtitle="You can turn them back on anytime under Scheduling in this agent's panel." tone="muted" />;
  if (phase === "confirmed") return <CardFrame title={`${isTask ? "Scheduled" : "Schedule saved"}: ${draft.title}`} subtitle={`${describeRule(draft.rule)} (${draft.timezone.replaceAll("_", " ")}). ${manage}`} tone="muted" />;
  // A widget's card has no record of its own, and the widget's times may have changed since this was shown, so an old one only points the way.
  if (past && !isTask) return <CardFrame title={`Update schedule for ${proposal.title}`} subtitle={`You can change it anytime under Scheduling in this agent's panel.`} tone="muted" />;

  const saving = phase === "saving";
  const blocked = draftProblem(draft, proposal.id, { isTask });

  async function confirm() {
    setPhase("saving");
    setError(undefined);
    if (isTask) {
      const result = await confirmSchedule(proposal.id, draft);
      if (result.ok) {
        setPhase("confirmed");
        onScheduled(result.body.message);
      } else if (result.status === 409) setPhase("confirmed");
      else if (result.status === 404) setPhase("gone");
      else {
        setPhase("open");
        setError(result.message);
      }
      return;
    }
    const result = await saveWidgetSchedule(proposal.id, { rule: draft.rule, timezone: draft.timezone, announce: true });
    if (result.ok) {
      setPhase("confirmed");
      notifyWidgetsChanged();
      if (result.body.message) onScheduled(result.body.message);
    } else if (result.status === 404) setPhase("gone");
    else {
      setPhase("open");
      setError(result.message);
    }
  }

  async function decline() {
    setPhase("saving");
    setError(undefined);
    const result = await declineSchedule(proposal.id);
    if (result.ok) setPhase("declined");
    else {
      setPhase("open");
      setError(result.message);
    }
  }

  async function pauseWidget() {
    setPhase("saving");
    setError(undefined);
    const result = await saveWidgetSchedule(proposal.id, { enabled: false, announce: true });
    if (result.ok) {
      setPhase("paused");
      notifyWidgetsChanged();
      if (result.body.message) onScheduled(result.body.message);
    } else {
      setPhase("open");
      setError(result.message);
    }
  }

  return (
    <CardFrame
      title={isTask ? (proposal.replaces ? `Change the schedule for ${proposal.title}` : "Confirm this schedule") : `Keep ${proposal.title} up to date`}
      subtitle={isTask ? "Check the details and change anything you like. Nothing is scheduled until you confirm." : "Automatic updates keep this widget's data current. Check the times and change them if you like."}
    >
      <form
        className="contents"
        onSubmit={(event) => {
          event.preventDefault();
          if (!blocked && !saving) void confirm();
        }}
      >
        <div className="border-t px-3.5 py-3">
          <ScheduleFields value={draft} onChange={setDraft} seed={proposal.id} isTask={isTask} widgets={widgets} disabled={saving} offered={offered} />
        </div>
        {isTask && (
          <p className="border-t px-3.5 py-2.5 text-xs leading-relaxed text-muted-foreground">
            {hasPermissions(draft.permissions) ? "Each run happens with nobody watching. It reports back here and does what's switched on above, and nothing else in your apps." : "Each run happens with nobody watching. It can look things up and report back here, but it won't send, post, buy or change anything."}
          </p>
        )}
        <footer className="flex flex-wrap items-center gap-2 border-t bg-muted/30 px-3.5 py-3">
          <Button type="submit" size="sm" disabled={saving || !!blocked}>
            {saving ? <LoaderCircle aria-hidden className="animate-spin" /> : <CalendarCheck />}
            {saving ? "Saving…" : "Confirm"}
          </Button>
          {isTask ? (
            <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => void decline()}>
              <X />
              Not now
            </Button>
          ) : (
            <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => void pauseWidget()}>
              <PauseCircle />
              Pause updates
            </Button>
          )}
          {error && (
            <span role="alert" className="flex basis-full items-start gap-1.5 text-xs text-destructive">
              <CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />
              {error}
            </span>
          )}
        </footer>
      </form>
    </CardFrame>
  );
}
