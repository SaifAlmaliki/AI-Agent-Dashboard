"use client";

import { useOptimistic, useRef, useState, useTransition, type KeyboardEvent } from "react";
import { Check, Loader2, Pencil, X } from "lucide-react";
import { updateAgentAction, type UpdateAgentInput } from "@/app/dashboard/actions";
import { AgentAvatar } from "@/components/dashboard/agent-avatar";
import { AgentPanelSection } from "@/components/dashboard/agent-panel-section";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "@/components/ui/popover";
import { Textarea } from "@/components/ui/textarea";
import { AGENT_AVATARS, AGENT_INSTRUCTIONS_MAX, AGENT_NAME_MAX } from "@/lib/agent-options";
import { cn } from "@/lib/utils";

/**
 * Open/save state for one editable agent field. The new value shows right away and rolls back if
 * the save fails. Focus returns to the edit button on close, because the field it was in unmounts.
 */
function useAgentField<T>(agentId: string, value: T, toInput: (next: T) => UpdateAgentInput) {
  const [shown, setShown] = useOptimistic(value);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string>();
  const [pending, startTransition] = useTransition();
  const triggerRef = useRef<HTMLButtonElement>(null);

  function close() {
    setEditing(false);
    setError(undefined);
    requestAnimationFrame(() => triggerRef.current?.focus());
  }

  function save(next: T) {
    if (next === value) return close();
    setError(undefined);
    startTransition(async () => {
      setShown(next);
      const res = await updateAgentAction(agentId, toInput(next));
      if (res.error) setError(res.error);
      else close();
    });
  }

  return { shown, editing, setEditing, error, pending, triggerRef, close, save };
}

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <p role="alert" className="mt-1.5 text-xs text-destructive">
      {message}
    </p>
  );
}

/** Avatar (saves on pick) and name (inline input), side by side. */
export function AgentIdentityEditor({
  agent,
  modelName,
}: {
  agent: { id: string; name: string; avatar: string; color: string };
  modelName: string;
}) {
  const avatar = useAgentField(agent.id, agent.avatar, (next) => ({ avatar: next }));
  const name = useAgentField(agent.id, agent.name, (next) => ({ name: next }));
  const [draft, setDraft] = useState(agent.name);
  const trimmed = draft.trim();

  function handleNameKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (trimmed && !name.pending) name.save(trimmed);
    } else if (event.key === "Escape") {
      // Only leave the field, not the sheet this panel may be in.
      event.preventDefault();
      event.stopPropagation();
      name.close();
    }
  }

  return (
    <div>
      {/* Right padding keeps the name clear of the sheet's close button on small screens. */}
      <div className="flex items-center gap-3 pr-8 lg:pr-0">
        <Popover open={avatar.editing} onOpenChange={avatar.setEditing}>
          <PopoverTrigger
            aria-label="Change avatar"
            title="Change avatar"
            className="relative shrink-0 rounded-2xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <AgentAvatar avatar={avatar.shown} color={agent.color} className="size-14 rounded-2xl" />
            <span className="absolute -right-1 -bottom-1 flex size-5 items-center justify-center rounded-full border bg-background text-muted-foreground shadow-sm">
              {avatar.pending ? <Loader2 className="size-3 animate-spin" /> : <Pencil className="size-2.5" />}
            </span>
          </PopoverTrigger>
          <PopoverContent align="start" sideOffset={8} className="w-72 rounded-xl p-3">
            <PopoverTitle className="text-sm font-semibold">Choose avatar</PopoverTitle>
            <div className="grid grid-cols-5 gap-1.5">
              {AGENT_AVATARS.map((option) => (
                <button
                  key={option.key}
                  type="button"
                  aria-label={option.label}
                  aria-pressed={option.key === avatar.shown}
                  title={option.label}
                  onClick={() => {
                    avatar.setEditing(false);
                    avatar.save(option.key);
                  }}
                  className={cn(
                    "flex aspect-square items-center justify-center rounded-xl border transition outline-none hover:border-foreground/20 focus-visible:ring-3 focus-visible:ring-ring/50",
                    option.key === avatar.shown && "border-primary ring-1 ring-primary",
                  )}
                >
                  <AgentAvatar avatar={option.key} color={agent.color} className="size-9 rounded-lg" />
                </button>
              ))}
            </div>
          </PopoverContent>
        </Popover>

        {name.editing ? (
          <div className="flex min-w-0 flex-1 items-center gap-1">
            <Input
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleNameKeyDown}
              maxLength={AGENT_NAME_MAX}
              disabled={name.pending}
              aria-label="Agent name"
              aria-invalid={!!name.error || !trimmed || undefined}
              autoFocus
              autoComplete="off"
              className="h-8 min-w-0 flex-1 px-2 font-semibold"
            />
            <Button
              size="icon-sm"
              aria-label="Save name"
              disabled={!trimmed || name.pending}
              onClick={() => name.save(trimmed)}
            >
              {name.pending ? <Loader2 className="animate-spin" /> : <Check />}
            </Button>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label="Cancel editing name"
              disabled={name.pending}
              onClick={name.close}
            >
              <X />
            </Button>
          </div>
        ) : (
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1">
              <h2 className="min-w-0 truncate text-base font-bold tracking-tight">{name.shown}</h2>
              <Button
                ref={name.triggerRef}
                size="icon-xs"
                variant="ghost"
                aria-label="Edit name"
                title="Edit name"
                className="shrink-0 text-muted-foreground"
                onClick={() => {
                  setDraft(name.shown);
                  name.setEditing(true);
                }}
              >
                <Pencil />
              </Button>
            </div>
            <p className="truncate text-xs text-muted-foreground">{modelName}</p>
          </div>
        )}
      </div>
      <FieldError message={name.error ?? avatar.error} />
    </div>
  );
}

/** Instructions text with an explicit Save/Cancel editor. */
export function AgentInstructionsEditor({ agentId, instructions }: { agentId: string; instructions: string }) {
  const field = useAgentField(agentId, instructions, (next) => ({ instructions: next }));
  const [draft, setDraft] = useState(instructions);

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      if (!field.pending) field.save(draft.trim());
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      field.close();
    }
  }

  return (
    <AgentPanelSection
      title="Instructions"
      action={
        !field.editing && (
          <Button
            ref={field.triggerRef}
            size="icon-xs"
            variant="ghost"
            aria-label="Edit instructions"
            title="Edit instructions"
            className="text-muted-foreground"
            onClick={() => {
              setDraft(field.shown);
              field.setEditing(true);
            }}
          >
            <Pencil />
          </Button>
        )
      }
    >
      {field.editing ? (
        <div>
          <Textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="e.g. You summarize research papers in plain language and always cite your sources."
            maxLength={AGENT_INSTRUCTIONS_MAX}
            disabled={field.pending}
            aria-label="Agent instructions"
            aria-invalid={!!field.error || undefined}
            autoFocus
            className="max-h-72 min-h-28 resize-none"
          />
          <FieldError message={field.error} />
          <div className="mt-2 flex justify-end gap-1.5">
            <Button size="sm" variant="ghost" disabled={field.pending} onClick={field.close}>
              Cancel
            </Button>
            <Button size="sm" disabled={field.pending} onClick={() => field.save(draft.trim())}>
              {field.pending && <Loader2 className="animate-spin" />}
              Save
            </Button>
          </div>
        </div>
      ) : (
        <p className="max-h-44 overflow-y-auto text-sm leading-relaxed wrap-break-word whitespace-pre-wrap text-muted-foreground">
          {field.shown || "None yet. The agent follows its default instructions."}
        </p>
      )}
    </AgentPanelSection>
  );
}
