"use client";

import { useCallback, useEffect, useState } from "react";
import { formatDistanceToNowStrict } from "date-fns";
import { CalendarClock, CheckCircle2, CircleAlert, CircleX, Ellipsis, Globe, LoaderCircle, Pencil, Play, RefreshCw, Send, Trash2 } from "lucide-react";
import { deleteSchedule, fetchScheduling, notifyWidgetsChanged, runScheduleNow, saveWidgetSchedule, setScheduleEnabled, updateWidgetNow, type ApiResult } from "@/components/schedules/api";
import { TaskScheduleDialog, WidgetScheduleDialog } from "@/components/schedules/schedule-dialog";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { actionLabel } from "@/lib/apps/catalog";
import { hasPermissions } from "@/lib/schedules/permissions";
import { describeRule, formatRunTime, type ScheduleRunView, type SchedulingView, type TaskScheduleView, type WidgetScheduleView } from "@/lib/schedules/rule";
import { cn } from "@/lib/utils";

const POLL_MS = 15_000;
const POLL_WHILE_RUNNING_MS = 4_000;
const RUNS_PAGE = 20;

/** Everything this agent has scheduled, the toggles that pause it, and what its runs did. */
export function SchedulingPanel({ agentId }: { agentId: string }) {
  const [view, setView] = useState<SchedulingView>();
  const [runLimit, setRunLimit] = useState(RUNS_PAGE);
  const [error, setError] = useState<string>();

  const reload = useCallback(async () => {
    const latest = await fetchScheduling(agentId, runLimit);
    if (latest) setView(latest);
  }, [agentId, runLimit]);

  const running = !!view && [...view.widgets, ...view.tasks].some((item) => item.running);
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible") void reload();
    };
    refresh();
    const timer = setInterval(refresh, running ? POLL_WHILE_RUNNING_MS : POLL_MS);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [reload, running]);

  /** Runs a change, shows its error if there is one, and then shows what the server says is true. */
  const act = useCallback(
    async (change: Promise<ApiResult>) => {
      setError(undefined);
      const result = await change;
      if (!result.ok) setError(result.message);
      await reload();
      return result.ok;
    },
    [reload],
  );

  if (!view) return <p className="text-sm text-muted-foreground">Loading schedules…</p>;

  const widgetOptions = view.widgets.map(({ id, title }) => ({ id, title }));

  return (
    <div className="flex min-w-0 flex-col gap-3">
      {!view.jobsAvailable && (
        <p className="rounded-lg border bg-muted/40 px-2.5 py-2 text-xs leading-relaxed text-muted-foreground">
          This app isn&apos;t at a public address yet, so the scheduling service can&apos;t reach it. Until it&apos;s deployed, schedules only run while someone has this page or the dashboard open.
        </p>
      )}
      {error && (
        <p role="alert" className="flex items-start gap-1.5 text-xs text-destructive">
          <CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />
          {error}
        </p>
      )}
      <Tabs defaultValue="widgets" className="min-w-0">
        <TabsList className="w-full">
          <TabsTrigger value="widgets" className="px-1 text-[11px]">
            Widget Scheduling
          </TabsTrigger>
          <TabsTrigger value="tasks" className="px-1 text-[11px]">
            Regular Scheduling
          </TabsTrigger>
          <TabsTrigger value="history" className="px-1 text-[11px]">
            History
          </TabsTrigger>
        </TabsList>

        <TabsContent value="widgets">
          {view.widgets.length > 0 ? (
            <ul className="flex flex-col divide-y">
              {view.widgets.map((widget) => (
                <WidgetRow
                  key={widget.id}
                  widget={widget}
                  onToggle={async (enabled) => {
                    setView((current) => current && { ...current, widgets: current.widgets.map((item) => (item.id === widget.id ? { ...item, enabled } : item)) });
                    if (await act(saveWidgetSchedule(widget.id, { enabled }))) notifyWidgetsChanged();
                  }}
                  onRunNow={async () => {
                    if (await act(updateWidgetNow(widget.id))) notifyWidgetsChanged();
                  }}
                  onSaved={() => void reload()}
                />
              ))}
            </ul>
          ) : (
            <Empty>When you add a widget from this agent, its automatic updates appear here. New widgets update twice a day, around 8 AM and 6 PM.</Empty>
          )}
        </TabsContent>

        <TabsContent value="tasks">
          {view.tasks.length > 0 ? (
            <ul className="flex flex-col divide-y">
              {view.tasks.map((task) => (
                <TaskRow
                  key={task.id}
                  task={task}
                  widgets={widgetOptions}
                  onToggle={(enabled) => {
                    setView((current) => current && { ...current, tasks: current.tasks.map((item) => (item.id === task.id ? { ...item, enabled } : item)) });
                    void act(setScheduleEnabled(task.id, enabled));
                  }}
                  onRunNow={() => void act(runScheduleNow(task.id))}
                  onDelete={() => void act(deleteSchedule(task.id))}
                  onSaved={() => void reload()}
                />
              ))}
            </ul>
          ) : (
            <Empty>Ask this agent to do something on a schedule, such as &quot;summarize AI news every morning at 8&quot;. It&apos;ll show you the details to confirm.</Empty>
          )}
        </TabsContent>

        <TabsContent value="history">
          {view.runs.length > 0 ? (
            <>
              <RunList runs={view.runs} />
              {view.hasMoreRuns && (
                <Button variant="ghost" size="sm" className="mt-1 w-full" onClick={() => setRunLimit((limit) => limit + RUNS_PAGE)}>
                  Show more
                </Button>
              )}
            </>
          ) : (
            <Empty>Every run of a schedule or a widget update appears here with its result.</Empty>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-2 text-sm text-muted-foreground">{children}</p>;
}

/** The line under a title that says what comes next. */
function whenLine({ enabled, nextRunAt, timezone, running, finished }: { enabled: boolean; nextRunAt: string | null; timezone: string; running: boolean; finished?: boolean }) {
  if (running) return "Running now…";
  if (finished) return "Finished";
  if (!enabled) return "Paused";
  return nextRunAt ? `Next: ${formatRunTime(nextRunAt, timezone)}` : "No more runs";
}

function LastRunLine({ lastRun }: { lastRun: WidgetScheduleView["lastRun"] }) {
  if (!lastRun || lastRun.status === "queued" || lastRun.status === "running") return null;
  const failed = lastRun.status === "failed";
  return (
    <p className={cn("truncate text-xs", failed ? "text-destructive" : "text-muted-foreground")}>
      Last run {failed ? "failed" : "succeeded"} {formatDistanceToNowStrict(new Date(lastRun.at), { addSuffix: true })}
    </p>
  );
}

function RowMenu({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger aria-label={`Options for ${title}`} className="flex size-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors outline-none hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50">
        <Ellipsis aria-hidden className="size-4" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function WidgetRow({ widget, onToggle, onRunNow, onSaved }: { widget: WidgetScheduleView; onToggle: (enabled: boolean) => void; onRunNow: () => void; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  return (
    <li className="flex items-start gap-2 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{widget.title}</p>
        <p className="text-xs text-muted-foreground">{describeRule(widget.rule)}</p>
        <p className="truncate text-xs text-muted-foreground">{whenLine(widget)}</p>
        <LastRunLine lastRun={widget.lastRun} />
      </div>
      <RowMenu title={widget.title}>
        <DropdownMenuItem onClick={() => setEditing(true)}>
          <Pencil />
          Change schedule
        </DropdownMenuItem>
        <DropdownMenuItem disabled={widget.running} onClick={onRunNow}>
          <RefreshCw />
          Update now
        </DropdownMenuItem>
      </RowMenu>
      <Switch className="mt-1" aria-label={`Automatic updates for ${widget.title}`} checked={widget.enabled} onCheckedChange={onToggle} />
      <WidgetScheduleDialog widget={widget} open={editing} onOpenChange={setEditing} onSaved={onSaved} />
    </li>
  );
}

function TaskRow({ task, widgets, onToggle, onRunNow, onDelete, onSaved }: { task: TaskScheduleView; widgets: { id: string; title: string }[]; onToggle: (enabled: boolean) => void; onRunNow: () => void; onDelete: () => void; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  return (
    <li className="flex items-start gap-2 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium" title={task.brief}>
          {task.title}
        </p>
        <p className="text-xs text-muted-foreground">{describeRule(task.rule)}</p>
        <p className="truncate text-xs text-muted-foreground">{whenLine(task)}</p>
        {task.widgetTitle && <p className="truncate text-xs text-muted-foreground">Refreshes {task.widgetTitle}</p>}
        {hasPermissions(task.permissions) && (
          <p className="flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
            <Send aria-hidden className="size-3 shrink-0" />
            <span className="truncate">Acts without asking: {[...task.permissions.actions.map(({ action }) => actionLabel(action)), ...(task.permissions.browser ? ["in the browser"] : [])].join(", ")}</span>
          </p>
        )}
        <LastRunLine lastRun={task.lastRun} />
      </div>
      <RowMenu title={task.title}>
        <DropdownMenuItem onClick={() => setEditing(true)}>
          <Pencil />
          Edit
        </DropdownMenuItem>
        <DropdownMenuItem disabled={task.running} onClick={onRunNow}>
          <Play />
          Run now
        </DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onClick={() => setConfirming(true)}>
          <Trash2 />
          Delete
        </DropdownMenuItem>
      </RowMenu>
      <Switch className="mt-1" aria-label={`Run ${task.title} on schedule`} disabled={task.finished} checked={task.enabled && !task.finished} onCheckedChange={onToggle} />

      <TaskScheduleDialog schedule={task} widgets={widgets} open={editing} onOpenChange={setEditing} onSaved={onSaved} />
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this schedule?</AlertDialogTitle>
            <AlertDialogDescription>{`"${task.title}" won't run again. Its past runs stay in the history.`}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                // This button doesn't close the dialog itself, and a failed delete keeps the row that holds it.
                setConfirming(false);
                onDelete();
              }}
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  );
}

function RunIcon({ status }: { status: string }) {
  if (status === "succeeded") return <CheckCircle2 role="img" aria-label="Succeeded" className="size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />;
  if (status === "failed") return <CircleX role="img" aria-label="Failed" className="size-4 shrink-0 text-destructive" />;
  return <LoaderCircle role="img" aria-label="Running" className="size-4 shrink-0 animate-spin text-primary" />;
}

function RunList({ runs }: { runs: ScheduleRunView[] }) {
  const [selectedId, setSelectedId] = useState<string>();
  const selected = runs.find((run) => run.id === selectedId);
  return (
    <>
      <ul className="flex flex-col divide-y">
        {runs.map((run) => (
          <li key={run.id}>
            <button type="button" onClick={() => setSelectedId(run.id)} className="flex w-full items-center gap-2.5 py-2.5 text-left outline-none hover:text-primary focus-visible:ring-3 focus-visible:ring-ring/50">
              <RunIcon status={run.status} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{run.title}</span>
                <span className="flex items-center gap-1 text-xs text-muted-foreground">
                  {run.kind === "widget" ? <CalendarClock aria-hidden className="size-3 shrink-0" /> : <Play aria-hidden className="size-3 shrink-0" />}
                  <span className="truncate">
                    {run.kind === "widget" ? "Widget" : "Task"} · {formatDistanceToNowStrict(new Date(run.createdAt), { addSuffix: true })}
                  </span>
                  {run.usedBrowser && <Globe role="img" aria-label="Used the cloud browser" className="size-3 shrink-0" />}
                  {run.actionsTaken.length > 0 && <Send role="img" aria-label="Sent or changed something" className="size-3 shrink-0" />}
                </span>
              </span>
              {run.duration && <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{run.duration}</span>}
            </button>
          </li>
        ))}
      </ul>

      <Dialog open={!!selected} onOpenChange={(open) => !open && setSelectedId(undefined)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{selected?.title}</DialogTitle>
            <DialogDescription>
              {selected && `${new Date(selected.createdAt).toLocaleString()}${selected.duration ? `, took ${selected.duration}` : ""}. ${selected.usedBrowser ? "Used the cloud browser." : "Ran with the agent's tools."}`}
            </DialogDescription>
          </DialogHeader>
          <div className={cn("max-h-[60svh] overflow-y-auto text-sm break-words whitespace-pre-wrap", selected?.error && "text-destructive")}>{selected?.error ?? selected?.result ?? "Still working on this."}</div>
          {selected && selected.actionsTaken.length > 0 && (
            <section className="flex max-h-[40svh] flex-col gap-2 overflow-y-auto border-t pt-3 text-xs">
              <h4 className="font-medium">What it sent or changed</h4>
              {selected.actionsTaken.map((taken, index) => (
                <div key={index} className="rounded-lg border p-2">
                  <p className={cn("font-medium", taken.ok === false && "text-destructive")}>
                    {taken.app}: {taken.action} {taken.ok === null ? "(outcome unknown, please check)" : taken.ok ? "(done)" : "(failed)"}
                  </p>
                  {taken.fields.map((field) => (
                    <p key={field.label} className="mt-1 break-words whitespace-pre-wrap text-muted-foreground">
                      <span className="font-medium">{field.label}:</span> {field.value}
                    </p>
                  ))}
                </div>
              ))}
            </section>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
