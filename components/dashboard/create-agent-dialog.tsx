"use client";

import { useState, useTransition, type TransitionStartFunction } from "react";
import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import { Check, Loader2 } from "lucide-react";
import { createAgentAction } from "@/app/dashboard/actions";
import { AgentAvatar } from "@/components/dashboard/agent-avatar";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { AGENT_AVATARS, AGENT_INSTRUCTIONS_MAX, AGENT_NAME_MAX, DEFAULT_AGENT_AVATAR, type AgentAvatarKey } from "@/lib/agent-options";
import { DASHBOARD_COLORS, DEFAULT_COLOR, type DashboardColorKey } from "@/lib/dashboard-options";
import { cn } from "@/lib/utils";

const COLOR_KEYS = Object.keys(DASHBOARD_COLORS) as DashboardColorKey[];
const FOCUS_RING = "outline-none focus-visible:ring-3 focus-visible:ring-ring/50";

/** Base UI unmounts the popup on close, so the form's state starts fresh on every open. */
export function CreateAgentDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (agentId: string) => void;
}) {
  const [pending, startTransition] = useTransition();

  return (
    <Dialog open={open} onOpenChange={(next) => !pending && onOpenChange(next)}>
      <DialogContent className="flex max-h-[min(90dvh,48rem)] flex-col gap-0 overflow-hidden rounded-2xl p-0 sm:max-w-xl">
        <CreateAgentForm
          pending={pending}
          startTransition={startTransition}
          onCreated={(id) => {
            onCreated(id);
            onOpenChange(false);
          }}
        />
      </DialogContent>
    </Dialog>
  );
}

function CreateAgentForm({
  pending,
  startTransition,
  onCreated,
}: {
  pending: boolean;
  startTransition: TransitionStartFunction;
  onCreated: (agentId: string) => void;
}) {
  const [name, setName] = useState("");
  const [avatar, setAvatar] = useState<AgentAvatarKey>(DEFAULT_AGENT_AVATAR);
  const [color, setColor] = useState<DashboardColorKey>(DEFAULT_COLOR);
  const [instructions, setInstructions] = useState("");
  const [error, setError] = useState<string>();

  const trimmed = name.trim();

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (pending) return;
    if (!trimmed) return setError("Please give your agent a name.");
    setError(undefined);
    startTransition(async () => {
      const res = await createAgentAction({ name: trimmed, avatar, color, instructions });
      if (res.error !== undefined) setError(res.error);
      else onCreated(res.id);
    });
  }

  return (
    <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
      <DialogHeader className="flex-row items-center gap-4 border-b p-5 pr-12">
        <AgentAvatar avatar={avatar} color={color} className="size-14 rounded-2xl shadow-lg" />
        <div className="grid min-w-0 gap-1">
          <DialogTitle className="truncate text-lg font-bold">{trimmed || "Create AI agent"}</DialogTitle>
          <DialogDescription>Give your agent a name, a look and instructions.</DialogDescription>
        </div>
      </DialogHeader>

      <div className="grid min-h-0 flex-1 gap-6 overflow-y-auto p-5">
        <div className="grid gap-2">
          <Label htmlFor="agent-name">Agent name</Label>
          <Input
            id="agent-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Research Buddy"
            maxLength={AGENT_NAME_MAX}
            autoFocus
            autoComplete="off"
            aria-invalid={(!!error && !trimmed) || undefined}
            className="h-11 rounded-xl bg-muted/40 px-3.5 text-sm focus-visible:bg-background"
          />
        </div>

        <Section label="Choose avatar">
          <RadioGroup
            aria-label="Choose avatar"
            value={avatar}
            onValueChange={(v) => setAvatar(v as AgentAvatarKey)}
            className="grid grid-cols-5 gap-2.5"
          >
            {AGENT_AVATARS.map((a) => (
              <Radio.Root
                key={a.key}
                value={a.key}
                aria-label={a.label}
                title={a.label}
                className={cn(
                  "relative flex h-16 cursor-pointer items-center justify-center rounded-2xl border bg-background transition-all hover:-translate-y-0.5 hover:shadow-md data-checked:border-primary data-checked:shadow-md data-checked:ring-1 data-checked:ring-primary",
                  FOCUS_RING,
                )}
              >
                <AgentAvatar avatar={a.key} color={color} className="size-12 rounded-xl" />
                {a.key === avatar && (
                  <span className="absolute -top-1.5 -right-1.5 flex size-5 items-center justify-center rounded-full bg-primary text-primary-foreground ring-2 ring-popover animate-in zoom-in-50">
                    <Check className="size-3" />
                  </span>
                )}
              </Radio.Root>
            ))}
          </RadioGroup>
        </Section>

        <Section label="Color">
          <RadioGroup
            aria-label="Color"
            value={color}
            onValueChange={(v) => setColor(v as DashboardColorKey)}
            className="flex flex-wrap gap-2 sm:gap-3"
          >
            {COLOR_KEYS.map((key) => (
              <Radio.Root
                key={key}
                value={key}
                aria-label={DASHBOARD_COLORS[key].label}
                title={DASHBOARD_COLORS[key].label}
                className={cn(
                  "relative flex size-8 cursor-pointer items-center justify-center rounded-full text-white ring-offset-2 ring-offset-popover transition-all hover:scale-110 data-checked:ring-2 data-checked:ring-foreground/70",
                  DASHBOARD_COLORS[key].swatch,
                  FOCUS_RING,
                )}
              >
                {key === color && <Check className="size-4" />}
              </Radio.Root>
            ))}
          </RadioGroup>
        </Section>

        <div className="grid gap-2">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="agent-instructions">Instructions</Label>
            <span className="text-xs text-muted-foreground">Optional</span>
          </div>
          <Textarea
            id="agent-instructions"
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder="e.g. You summarize research papers in plain language and always cite your sources."
            maxLength={AGENT_INSTRUCTIONS_MAX}
            rows={3}
            className="max-h-40 min-h-20 resize-none rounded-xl bg-muted/40 px-3.5 py-2.5 text-sm focus-visible:bg-background"
          />
        </div>
      </div>

      <DialogFooter className="mx-0 mb-0 items-center rounded-none p-4">
        {error && (
          <p role="alert" className="w-full text-sm text-destructive sm:mr-auto sm:w-auto">
            {error}
          </p>
        )}
        <DialogClose
          disabled={pending}
          render={<Button type="button" variant="outline" className="h-10 w-full rounded-xl px-5 sm:w-auto" />}
        >
          Cancel
        </DialogClose>
        <Button
          type="submit"
          disabled={!trimmed || pending}
          className="h-10 w-full rounded-xl px-5 font-semibold shadow-md shadow-primary/25 sm:w-auto"
        >
          {pending && <Loader2 className="animate-spin" />}
          Create Agent
        </Button>
      </DialogFooter>
    </form>
  );
}

/** Label + control group. Uses a div, since the radio groups carry their own accessible names. */
function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-2.5">
      <span className="text-sm font-medium">{label}</span>
      {children}
    </div>
  );
}
