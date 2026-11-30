"use client";

import { useState, useTransition } from "react";
import { ArrowLeft, ArrowRight, Check, Loader2 } from "lucide-react";
import { createDashboardAction } from "@/app/dashboard/create/actions";
import { TemplatePreview } from "@/components/dashboard/template-preview";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  DASHBOARD_COLORS,
  DASHBOARD_ICONS,
  DASHBOARD_NAME_MAX,
  DASHBOARD_TEMPLATES,
  DEFAULT_COLOR,
  DEFAULT_ICON,
  DEFAULT_TEMPLATE,
  type DashboardColorKey,
  type DashboardIconKey,
  type DashboardTemplateKey,
} from "@/lib/dashboard-options";
import { cn } from "@/lib/utils";

const STEPS = ["Details", "Template"] as const;

export function CreateDashboardWizard() {
  const [step, setStep] = useState<0 | 1>(0);
  const [name, setName] = useState("");
  const [icon, setIcon] = useState<DashboardIconKey>(DEFAULT_ICON);
  const [color, setColor] = useState<DashboardColorKey>(DEFAULT_COLOR);
  const [template, setTemplate] = useState<DashboardTemplateKey>(DEFAULT_TEMPLATE);
  const [error, setError] = useState<string>();
  const [pending, startTransition] = useTransition();

  const trimmed = name.trim();
  const Icon = DASHBOARD_ICONS[icon];
  const c = DASHBOARD_COLORS[color];

  function next(e: React.FormEvent) {
    e.preventDefault();
    if (!trimmed) return setError("Please give your dashboard a name.");
    setError(undefined);
    setStep(1);
  }

  function create() {
    setError(undefined);
    startTransition(async () => {
      // Redirects to /dashboard on success; only returns on error.
      const res = await createDashboardAction({ name: trimmed, icon, color, template });
      if (res?.error) setError(res.error);
    });
  }

  return (
    <div className="w-full max-w-3xl">
      {/* Stepper */}
      <ol className="mb-8 flex items-center justify-center gap-3 text-sm font-medium">
        {STEPS.map((label, i) => (
          <li key={label} className="flex items-center gap-3">
            {i > 0 && <span className={cn("h-px w-10 sm:w-16", step >= i ? "bg-primary" : "bg-border")} />}
            <span className={cn("flex items-center gap-2", step >= i ? "text-foreground" : "text-muted-foreground")}>
              <span
                className={cn(
                  "flex size-7 items-center justify-center rounded-full border text-xs font-semibold transition-colors",
                  step > i && "border-primary bg-primary text-primary-foreground",
                  step === i && "border-primary text-primary ring-4 ring-primary/15",
                )}
              >
                {step > i ? <Check className="size-3.5" /> : i + 1}
              </span>
              {label}
            </span>
          </li>
        ))}
      </ol>

      <div className="rounded-3xl border bg-card p-6 shadow-xl shadow-primary/5 sm:p-8">
        {step === 0 ? (
          <form onSubmit={next} className="grid gap-7">
            <div className="flex items-center gap-4">
              <span
                className={cn(
                  "flex size-14 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br text-white shadow-lg transition-colors",
                  c.tile,
                )}
              >
                <Icon className="size-6" />
              </span>
              <div className="min-w-0">
                <h1 className="truncate text-2xl font-bold">{trimmed || "Create your dashboard"}</h1>
                <p className="text-sm text-muted-foreground">Name it, pick an icon and a color. You can change these later.</p>
              </div>
            </div>

            <div className="grid gap-2">
              <Label htmlFor="dashboard-name">Dashboard name</Label>
              <Input
                id="dashboard-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. My Workspace"
                maxLength={DASHBOARD_NAME_MAX}
                autoFocus
                autoComplete="off"
                aria-invalid={!!error || undefined}
                className="h-11 rounded-xl bg-muted/40 px-3.5 text-sm focus-visible:bg-background"
              />
            </div>

            <fieldset className="grid gap-3">
              <legend className="mb-3 text-sm font-medium">Icon</legend>
              <div role="radiogroup" aria-label="Icon" className="grid grid-cols-8 gap-2">
                {(Object.entries(DASHBOARD_ICONS) as [DashboardIconKey, (typeof DASHBOARD_ICONS)[DashboardIconKey]][]).map(
                  ([key, ItemIcon]) => {
                    const selected = key === icon;
                    return (
                      <button
                        key={key}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        aria-label={key}
                        onClick={() => setIcon(key)}
                        className={cn(
                          "flex aspect-square items-center justify-center rounded-xl border transition-all outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50",
                          selected
                            ? cn("border-transparent bg-gradient-to-br text-white shadow-md", c.tile)
                            : "bg-background text-muted-foreground",
                        )}
                      >
                        <ItemIcon className="size-5" />
                      </button>
                    );
                  },
                )}
              </div>
            </fieldset>

            <fieldset className="grid gap-3">
              <legend className="mb-3 text-sm font-medium">Color</legend>
              <div role="radiogroup" aria-label="Color" className="flex flex-wrap gap-3">
                {(Object.entries(DASHBOARD_COLORS) as [DashboardColorKey, (typeof DASHBOARD_COLORS)[DashboardColorKey]][]).map(
                  ([key, value]) => {
                    const selected = key === color;
                    return (
                      <button
                        key={key}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        aria-label={value.label}
                        title={value.label}
                        onClick={() => setColor(key)}
                        className={cn(
                          "flex size-9 items-center justify-center rounded-full text-white ring-offset-2 ring-offset-card transition-all outline-none hover:scale-110 focus-visible:ring-3 focus-visible:ring-ring/50",
                          value.swatch,
                          selected && "ring-2 ring-foreground/70",
                        )}
                      >
                        {selected && <Check className="size-4" />}
                      </button>
                    );
                  },
                )}
              </div>
            </fieldset>

            {error && <ErrorMessage>{error}</ErrorMessage>}

            <div className="flex justify-end border-t pt-6">
              <Button type="submit" disabled={!trimmed} className="h-11 rounded-xl px-6 text-sm font-semibold shadow-lg shadow-primary/25">
                Next
                <ArrowRight />
              </Button>
            </div>
          </form>
        ) : (
          <div className="grid gap-7">
            <div>
              <h1 className="text-2xl font-bold">Choose a template</h1>
              <p className="text-sm text-muted-foreground">
                Start <span className="font-medium text-foreground">{trimmed}</span> from a layout that fits how you work.
              </p>
            </div>

            <div role="radiogroup" aria-label="Template" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {DASHBOARD_TEMPLATES.map((t) => {
                const selected = t.key === template;
                return (
                  <button
                    key={t.key}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    onClick={() => setTemplate(t.key)}
                    className={cn(
                      "group relative flex flex-col gap-3 rounded-2xl border bg-background p-3 text-left transition-all outline-none hover:-translate-y-0.5 hover:shadow-lg focus-visible:ring-3 focus-visible:ring-ring/50",
                      selected ? "border-primary shadow-lg shadow-primary/10 ring-1 ring-primary" : "hover:border-foreground/20",
                    )}
                  >
                    <TemplatePreview template={t.key} color={color} />
                    <div className="px-1 pb-1">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold">{t.name}</span>
                        {t.key === DEFAULT_TEMPLATE && (
                          <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                            Default
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{t.description}</p>
                    </div>
                    <span
                      className={cn(
                        "absolute top-5 right-5 flex size-6 items-center justify-center rounded-full border-2 bg-card transition-all",
                        selected ? "border-primary bg-primary text-primary-foreground" : "border-border opacity-0 group-hover:opacity-100",
                      )}
                    >
                      {selected && <Check className="size-3.5" />}
                    </span>
                  </button>
                );
              })}
            </div>

            {error && <ErrorMessage>{error}</ErrorMessage>}

            <div className="flex items-center justify-between border-t pt-6">
              <Button
                type="button"
                variant="outline"
                onClick={() => setStep(0)}
                disabled={pending}
                className="h-11 rounded-xl px-5 text-sm font-semibold"
              >
                <ArrowLeft />
                Back
              </Button>
              <Button
                type="button"
                onClick={create}
                disabled={pending}
                className="h-11 rounded-xl px-6 text-sm font-semibold shadow-lg shadow-primary/25"
              >
                {pending ? <Loader2 className="animate-spin" /> : <Check />}
                Create dashboard
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function ErrorMessage({ children }: { children: React.ReactNode }) {
  return (
    <p role="alert" className="rounded-xl border border-destructive/20 bg-destructive/5 px-3.5 py-2.5 text-sm text-destructive">
      {children}
    </p>
  );
}
