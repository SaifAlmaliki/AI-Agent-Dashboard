"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Check, CheckCircle2, CircleAlert, LayoutGrid, LoaderCircle, RefreshCw, Sparkles, X } from "lucide-react";
import { CardFrame } from "@/components/dashboard/chat-cards";
import { Button } from "@/components/ui/button";
import { WidgetFace } from "@/components/widgets/widget-face";
import { cn } from "@/lib/utils";
import { describeRule } from "@/lib/schedules/rule";
import type { ChatCard } from "@/lib/agent-runtime/protocol";
import { type WidgetProposal, type WidgetProposalOutcome, type WidgetRecord } from "@/lib/widgets/spec";

/** Asks before the agent spends any effort on designs. Saved cards from earlier visits have been answered or passed by. */
export function WidgetOfferCard({ title, reason, past, onAnswer }: { title: string; reason: string; past?: boolean; onAnswer: (yes: boolean) => void }) {
  const [answered, setAnswered] = useState<"yes" | "no">();

  if (past || answered) {
    return <CardFrame title={answered === "no" ? `No widget for ${title}` : `Suggested a widget for ${title}`} tone="muted" />;
  }

  return (
    <CardFrame title="Do you want to add a widget for this?" subtitle={`I can create a widget and add it to your dashboard. ${reason}`}>
      <footer className="flex flex-wrap items-center gap-2 border-t bg-muted/30 px-3.5 py-3">
        <Button
          size="sm"
          onClick={() => {
            setAnswered("yes");
            onAnswer(true);
          }}
        >
          <Sparkles />
          Yes, create it
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            setAnswered("no");
            onAnswer(false);
          }}
        >
          <X />
          No thanks
        </Button>
      </footer>
    </CardFrame>
  );
}

type PickState = { phase: "choosing" } | { phase: "building"; index: number } | { phase: "added"; index: number } | { phase: "gone" } | { phase: "failed"; message: string };

function pickStateFrom(outcome?: WidgetProposalOutcome): PickState {
  if (outcome?.status === "added") return { phase: "added", index: outcome.chosen };
  return outcome?.status === "gone" ? { phase: "gone" } : { phase: "choosing" };
}

/** The designs drawn with the real data, as they'll look at Medium. Picking one builds its other sizes and adds it, or applies the edit to the widget it changes. */
export function WidgetDesignsCard({ proposal, outcome, onAdded, onRetry }: { proposal: WidgetProposal; outcome?: WidgetProposalOutcome; onAdded: (widget: WidgetRecord, message: string, cards: ChatCard[]) => void; onRetry: () => void }) {
  const [state, setState] = useState<PickState>(() => pickStateFrom(outcome));
  const edit = proposal.edit;
  const updates = proposal.schedule ? `Updates on its own: ${describeRule(proposal.schedule).replace(/^[A-Z]/, (first) => first.toLowerCase())}. You can change that after adding it.` : proposal.cadence ? "Updates on its own." : "A snapshot: it won't update.";

  async function pick(index: number) {
    setState({ phase: "building", index });
    const response = await fetch(`/api/widgets/${proposal.id}/select`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ design: index }),
    }).catch(() => undefined);
    const body: { widget?: WidgetRecord; message?: string; cards?: ChatCard[]; error?: string } = (await response?.json().catch(() => ({}))) ?? {};
    if (response?.ok && body.widget) {
      setState({ phase: "added", index });
      onAdded(body.widget, body.message ?? "", body.cards ?? []);
    } else if (response?.status === 409) {
      setState({ phase: "added", index });
    } else {
      setState({ phase: "failed", message: body.error ?? "That didn't work. Please try again." });
    }
  }

  if (state.phase === "gone") return <CardFrame title={`Designs for ${proposal.title}`} subtitle="This widget was deleted, or these designs expired. Ask the agent if you'd like a new one." tone="muted" />;

  if (state.phase === "added") {
    const design = proposal.designs[state.index];
    const addedSubtitle = edit ? "Your dashboard shows the new version now." : design ? `${design.name} design, on your dashboard at Medium size.` : "On your dashboard at Medium size.";
    return (
      <CardFrame title={`${edit ? "Updated" : "Added"}: ${proposal.title}`} subtitle={addedSubtitle} tone="muted">
        <footer className="border-t px-3.5 py-3">
          <Button size="sm" variant="outline" render={<Link href="/dashboard" />} nativeButton={false}>
            <LayoutGrid />
            Open dashboard
          </Button>
        </footer>
      </CardFrame>
    );
  }

  const building = state.phase === "building";
  return (
    <CardFrame
      title={edit ? `Review the change to ${proposal.title}` : `Pick a design for ${proposal.title}`}
      subtitle={edit ? "Nothing changes until you apply it." : `${proposal.subtitle ? `${proposal.subtitle} ` : ""}${updates} You can switch sizes after adding it.`}
      className="max-w-2xl"
    >
      {edit && (
        <ul className="flex list-disc flex-col gap-1 border-t py-2.5 pr-3.5 pl-7 text-xs break-words text-muted-foreground">
          {edit.changes.map((change) => (
            <li key={change}>{change}</li>
          ))}
        </ul>
      )}
      <ul className={cn("grid gap-3 border-t bg-muted/30 p-3", proposal.designs.length > 1 && "sm:grid-cols-2")}>
        {proposal.designs.map((design, index) => (
          <li key={index} className={cn("flex min-w-0 flex-col gap-2", proposal.designs.length === 1 && "sm:max-w-sm")}>
            {/* Inert so its links can't be clicked and a keyboard skips it. The button below is the way to choose. */}
            <div inert className="h-44">
              <WidgetFace title={proposal.title} look={design} data={proposal.data} size="medium" interactive={false} />
            </div>
            <Button size="sm" variant="outline" disabled={building} onClick={() => void pick(index)} className="w-full justify-between" aria-label={`${edit ? "Apply" : "Use"} the ${design.name} design`}>
              <span className="truncate">{design.name}</span>
              <span className="flex shrink-0 items-center gap-1 text-muted-foreground">
                {building && state.index === index ? <LoaderCircle aria-hidden className="animate-spin" /> : <Check aria-hidden />}
                {edit ? "Apply" : "Use this"}
              </span>
            </Button>
          </li>
        ))}
      </ul>
      <footer className="flex min-h-11 flex-wrap items-center gap-2 border-t px-3.5 py-2 text-xs text-muted-foreground">
        {building ? (
          <span role="status" className="flex items-center gap-1.5">
            <LoaderCircle aria-hidden className="size-3.5 animate-spin text-primary" />
            {edit ? "Applying your change…" : "Adding it to your dashboard…"}
          </span>
        ) : state.phase === "failed" ? (
          <span role="alert" className="flex items-center gap-1.5 text-destructive">
            <CircleAlert aria-hidden className="size-3.5" />
            {state.message}
          </span>
        ) : (
          <span className="flex items-center gap-1.5">
            <CheckCircle2 aria-hidden className="size-3.5" />
            Shown with your real data
            <ArrowRight aria-hidden className="size-3" />
            Medium size
          </span>
        )}
        <Button size="sm" variant="ghost" disabled={building} onClick={onRetry} className="ml-auto">
          <RefreshCw />
          Show other designs
        </Button>
      </footer>
    </CardFrame>
  );
}
