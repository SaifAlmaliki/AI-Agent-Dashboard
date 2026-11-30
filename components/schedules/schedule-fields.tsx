"use client";

import { useEffect, useId, useState } from "react";
import { Plus, X } from "lucide-react";
import type { ScheduleDraft } from "@/components/schedules/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { actionLabel, appForAction } from "@/lib/apps/catalog";
import { hasPermissions, NO_PERMISSIONS, type SchedulePermissions } from "@/lib/schedules/permissions";
import { formatRunTime, INTERVAL_LABELS, INTERVAL_MINUTES, MAX_DAY_OF_MONTH, nextRunAfter, ruleProblem, scheduleRuleSchema, WEEKDAY_LABELS, type ScheduleRule } from "@/lib/schedules/rule";
import { cn } from "@/lib/utils";

const MAX_TIMES = 4;

type Frequency = "once" | "interval" | "daily" | "twice" | "weekly" | "monthly";

const FREQUENCY_LABELS: Record<Frequency, string> = { once: "One time", interval: "At an interval", daily: "Every day", twice: "Twice a day", weekly: "Every week", monthly: "Every month" };

const frequencyOf = (rule: ScheduleRule): Frequency => (rule.kind === "daily" ? (rule.times.length === 2 ? "twice" : "daily") : rule.kind);
const firstTime = (rule: ScheduleRule) => (rule.kind === "daily" ? rule.times[0] : rule.kind === "interval" ? undefined : rule.time) || "09:00";

/** Tomorrow on the calendar in that timezone, so a new one-time schedule starts on a date that's still ahead. */
function tomorrowIn(timezone: string): string {
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  const [year, month, day] = today.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + 1)).toISOString().slice(0, 10);
}

function ruleFor(frequency: Frequency, current: ScheduleRule, timezone: string): ScheduleRule {
  const time = firstTime(current);
  switch (frequency) {
    case "once":
      return { kind: "once", date: tomorrowIn(timezone), time };
    case "interval":
      return { kind: "interval", minutes: 60 };
    case "daily":
      return { kind: "daily", times: [time] };
    case "twice":
      return { kind: "daily", times: ["08:00", "18:00"] };
    case "weekly":
      return { kind: "weekly", days: [1], time };
    case "monthly":
      return { kind: "monthly", day: 1, time };
  }
}

/** What stops this draft from being saved, in words for the user. The server checks all of this again. */
export function draftProblem(draft: ScheduleDraft, seed: string, { isTask }: { isTask: boolean }): string | undefined {
  if (isTask && !draft.title.trim()) return "Give it a name.";
  if (isTask && !draft.brief.trim()) return "Say what it should do.";
  if (isTask && draft.permissions.actions.some(({ fixed }) => fixed.some(({ value }) => !value.trim()))) return "Fill in where each action should go.";
  if (draft.rule.kind === "weekly" && draft.rule.days.length === 0) return "Pick at least one day.";
  if (!scheduleRuleSchema.safeParse(draft.rule).success) return "Pick a date and time.";
  return ruleProblem(draft.rule, draft.timezone, seed);
}

/** The form behind every schedule: the chat's card, editing a task, and a widget's update times. Widgets only show the "when". */
export function ScheduleFields({ value, onChange, seed, isTask, widgets = [], disabled, paused, offered = NO_PERMISSIONS }: { value: ScheduleDraft; onChange: (draft: ScheduleDraft) => void; seed: string; isTask: boolean; widgets?: { id: string; title: string }[]; disabled?: boolean; paused?: boolean; /** What the agent listed, which the user can switch off here. */ offered?: SchedulePermissions }) {
  const id = useId();
  const { rule } = value;
  const setRule = (next: ScheduleRule) => onChange({ ...value, rule: next });

  // Browsers and the server list timezones differently, so the full list only arrives after the first render.
  const [timezones, setTimezones] = useState<string[]>([]);
  useEffect(() => {
    setTimezones(Intl.supportedValuesOf("timeZone"));
  }, []);
  const zoneOptions = timezones.includes(value.timezone) ? timezones : [value.timezone, ...timezones];

  const problem = draftProblem(value, seed, { isTask });
  const next = !problem && !paused ? nextRunAfter(rule, value.timezone, seed) : null;

  return (
    <fieldset disabled={disabled} className="flex min-w-0 flex-col gap-3">
      {isTask && (
        <>
          <Field label="Name" htmlFor={`${id}-title`}>
            <Input id={`${id}-title`} value={value.title} maxLength={120} onChange={(event) => onChange({ ...value, title: event.target.value })} />
          </Field>
          <Field label="What it does each time" htmlFor={`${id}-brief`}>
            <Textarea id={`${id}-brief`} rows={3} value={value.brief} maxLength={4_000} onChange={(event) => onChange({ ...value, brief: event.target.value })} className="max-h-40" />
          </Field>
        </>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Frequency" htmlFor={`${id}-frequency`}>
          <NativeSelect id={`${id}-frequency`} className="w-full" value={frequencyOf(rule)} onChange={(event) => setRule(ruleFor(event.target.value as Frequency, rule, value.timezone))}>
            {(Object.keys(FREQUENCY_LABELS) as Frequency[])
              .filter((frequency) => isTask || frequency !== "once")
              .map((frequency) => (
                <NativeSelectOption key={frequency} value={frequency}>
                  {FREQUENCY_LABELS[frequency]}
                </NativeSelectOption>
              ))}
          </NativeSelect>
        </Field>

        <Field label="Timezone" htmlFor={`${id}-timezone`}>
          <NativeSelect id={`${id}-timezone`} className="w-full" value={value.timezone} onChange={(event) => onChange({ ...value, timezone: event.target.value })}>
            {zoneOptions.map((zone) => (
              <NativeSelectOption key={zone} value={zone}>
                {zone.replaceAll("_", " ")}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
      </div>

      {rule.kind === "once" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Date" htmlFor={`${id}-date`}>
            <Input id={`${id}-date`} type="date" value={rule.date} onChange={(event) => setRule({ ...rule, date: event.target.value })} />
          </Field>
          <Field label="Time" htmlFor={`${id}-time`}>
            <Input id={`${id}-time`} type="time" value={rule.time} onChange={(event) => setRule({ ...rule, time: event.target.value })} />
          </Field>
        </div>
      )}

      {rule.kind === "interval" && (
        <Field label="Runs every" htmlFor={`${id}-interval`}>
          <NativeSelect id={`${id}-interval`} className="w-full" value={rule.minutes} onChange={(event) => setRule({ kind: "interval", minutes: Number(event.target.value) as (typeof INTERVAL_MINUTES)[number] })}>
            {INTERVAL_MINUTES.map((minutes) => (
              <NativeSelectOption key={minutes} value={minutes}>
                {INTERVAL_LABELS[minutes]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
      )}

      {rule.kind === "daily" && (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-time-0`}>{rule.times.length === 1 ? "Time" : "Times"}</Label>
          <div className="flex flex-wrap items-center gap-2">
            {rule.times.map((time, index) => (
              <div key={index} className="flex items-center gap-1">
                <Input id={`${id}-time-${index}`} aria-label={`Time ${index + 1}`} type="time" value={time} className="w-32" onChange={(event) => setRule({ kind: "daily", times: rule.times.map((other, at) => (at === index ? event.target.value : other)) })} />
                {rule.times.length > 1 && (
                  <Button type="button" size="icon-xs" variant="ghost" aria-label={`Remove time ${index + 1}`} onClick={() => setRule({ kind: "daily", times: rule.times.filter((_, at) => at !== index) })}>
                    <X />
                  </Button>
                )}
              </div>
            ))}
            {rule.times.length < MAX_TIMES && (
              <Button type="button" size="xs" variant="outline" onClick={() => setRule({ kind: "daily", times: [...rule.times, "12:00"] })}>
                <Plus />
                Add a time
              </Button>
            )}
          </div>
        </div>
      )}

      {rule.kind === "weekly" && (
        <div className="flex flex-col gap-3">
          <div role="group" aria-label="Days" className="flex flex-col gap-1.5">
            <span className="text-sm leading-none font-medium">Days</span>
            <div className="flex flex-wrap gap-1">
              {WEEKDAY_LABELS.map((label, day) => {
                const on = rule.days.includes(day);
                return (
                  <button
                    key={label}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setRule({ ...rule, days: on ? rule.days.filter((other) => other !== day) : [...rule.days, day].sort((a, b) => a - b) })}
                    className={cn("h-7 rounded-md border px-2 text-xs font-medium transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50", on ? "border-primary bg-primary text-primary-foreground" : "bg-transparent text-muted-foreground hover:text-foreground")}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
          <Field label="Time" htmlFor={`${id}-time`}>
            <Input id={`${id}-time`} type="time" value={rule.time} className="w-32" onChange={(event) => setRule({ ...rule, time: event.target.value })} />
          </Field>
        </div>
      )}

      {rule.kind === "monthly" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Day of the month" htmlFor={`${id}-day`}>
            <NativeSelect id={`${id}-day`} className="w-full" value={rule.day} onChange={(event) => setRule({ ...rule, day: Number(event.target.value) })}>
              {Array.from({ length: MAX_DAY_OF_MONTH }, (_, index) => index + 1).map((day) => (
                <NativeSelectOption key={day} value={day}>
                  {day}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </Field>
          <Field label="Time" htmlFor={`${id}-time`}>
            <Input id={`${id}-time`} type="time" value={rule.time} onChange={(event) => setRule({ ...rule, time: event.target.value })} />
          </Field>
        </div>
      )}

      {isTask && (
        <div className="flex items-start justify-between gap-3">
          <Label htmlFor={`${id}-browser`} className="flex-col items-start gap-0.5">
            Use the cloud browser
            <span className="text-xs font-normal text-muted-foreground">For logins, clicking, or pages that plain reading can&apos;t get. Otherwise the agent uses its other tools.</span>
          </Label>
          <Switch id={`${id}-browser`} disabled={disabled} checked={value.useBrowser} onCheckedChange={(checked) => onChange({ ...value, useBrowser: checked })} />
        </div>
      )}

      {isTask && hasPermissions(offered) && <PermissionFields id={id} value={value} onChange={onChange} offered={offered} disabled={disabled} />}

      {isTask && widgets.length > 0 && (
        <Field label="Refresh a widget after each run" htmlFor={`${id}-widget`}>
          <NativeSelect id={`${id}-widget`} className="w-full" value={value.widgetId ?? ""} onChange={(event) => onChange({ ...value, widgetId: event.target.value || null })}>
            <NativeSelectOption value="">None</NativeSelectOption>
            {widgets.map((widget) => (
              <NativeSelectOption key={widget.id} value={widget.id}>
                {widget.title}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
      )}

      {problem ? (
        <p role="alert" className="text-xs text-destructive">
          {problem}
        </p>
      ) : (
        next && (
          <p className="text-xs text-muted-foreground" suppressHydrationWarning>
            Next run: <span className="font-medium text-foreground" suppressHydrationWarning>{formatRunTime(next, value.timezone)}</span>
          </p>
        )
      )}
    </fieldset>
  );
}

/** The part of the form that lets a run act with nobody watching, so it spells out exactly what and where. */
function PermissionFields({ id, value, onChange, offered, disabled }: { id: string; value: ScheduleDraft; onChange: (draft: ScheduleDraft) => void; offered: SchedulePermissions; disabled?: boolean }) {
  const { permissions } = value;
  const setPermissions = (next: SchedulePermissions) => onChange({ ...value, permissions: next });
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-amber-500/40 bg-amber-500/5 p-3">
      <div>
        <p className="text-sm font-medium">Each run does this without asking you</p>
        <p className="text-xs text-muted-foreground">Nobody checks it first. Switch off anything you didn&apos;t ask for.</p>
      </div>
      {offered.actions.map((action, index) => {
        const current = permissions.actions.find((item) => item.action === action.action);
        return (
          <div key={action.action} className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-3">
              <span id={`${id}-action-${index}`} className="min-w-0 text-sm">
                {appForAction(action.action)?.name ?? "App"}: {actionLabel(action.action)}
              </span>
              <Switch
                aria-labelledby={`${id}-action-${index}`}
                disabled={disabled}
                checked={!!current}
                onCheckedChange={(checked) => setPermissions({ ...permissions, actions: checked ? [...permissions.actions, action] : permissions.actions.filter((item) => item.action !== action.action) })}
              />
            </div>
            {current?.fixed.map(({ name, value: fixedValue }) => (
              <Field key={name} label={`Always: ${name.replace(/_/g, " ")}`} htmlFor={`${id}-fixed-${index}-${name}`}>
                <Input
                  id={`${id}-fixed-${index}-${name}`}
                  value={fixedValue}
                  maxLength={500}
                  onChange={(event) =>
                    setPermissions({ ...permissions, actions: permissions.actions.map((item) => (item.action === action.action ? { ...item, fixed: item.fixed.map((fixed) => (fixed.name === name ? { ...fixed, value: event.target.value } : fixed)) } : item)) })
                  }
                />
              </Field>
            ))}
            {current && current.fixed.length === 0 && <p className="text-xs text-muted-foreground">It has no set destination, and the agent writes the content each run.</p>}
          </div>
        );
      })}
      {offered.browser && (
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-3">
            <span id={`${id}-browser-action`} className="text-sm">
              In the browser
            </span>
            <Switch aria-labelledby={`${id}-browser-action`} disabled={disabled} checked={!!permissions.browser} onCheckedChange={(checked) => setPermissions({ ...permissions, browser: checked ? offered.browser : null })} />
          </div>
          {permissions.browser !== null && (
            <>
              <Input aria-labelledby={`${id}-browser-action`} value={permissions.browser} maxLength={300} onChange={(event) => setPermissions({ ...permissions, browser: event.target.value })} />
              <p className="text-xs text-muted-foreground">The agent is told to submit only this, but the browser can&apos;t be limited as strictly as apps. Use this on sites where a mistake is easy to fix.</p>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Field({ label, htmlFor, children }: { label: string; htmlFor: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
    </div>
  );
}
