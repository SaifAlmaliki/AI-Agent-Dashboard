import type { SchedulePermissions } from "@/lib/schedules/permissions";
import type { ScheduleRule, SchedulingView } from "@/lib/schedules/rule";
import type { WidgetRecord } from "@/lib/widgets/spec";

/** Fired when a widget changes outside the hook that holds it. */
export const WIDGETS_CHANGED_EVENT = "agentic:widgets-changed";
export const notifyWidgetsChanged = () => window.dispatchEvent(new Event(WIDGETS_CHANGED_EVENT));

export type ApiResult<T = unknown> = { ok: true; body: T } | { ok: false; status: number; message: string };

/** A failed request comes back as words for the user, so callers don't each handle a dropped connection. */
async function send<T>(url: string, method: string, body?: unknown): Promise<ApiResult<T>> {
  const response = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) }).catch(() => undefined);
  if (!response) return { ok: false, status: 0, message: "That didn't go through. Check your connection and try again." };
  const json = await response.json().catch(() => ({}));
  return response.ok ? { ok: true, body: json } : { ok: false, status: response.status, message: json.error ?? "That didn't work. Please try again." };
}

export async function fetchScheduling(agentId: string, runs: number): Promise<SchedulingView | undefined> {
  const response = await fetch(`/api/agents/${agentId}/schedules?runs=${runs}`, { cache: "no-store" }).catch(() => undefined);
  return response?.ok ? response.json() : undefined;
}

export type ScheduleDraft = { title: string; brief: string; rule: ScheduleRule; timezone: string; useBrowser: boolean; widgetId: string | null; permissions: SchedulePermissions };

export const confirmSchedule = (id: string, schedule: ScheduleDraft) => send<{ message: string }>(`/api/schedules/${id}/confirm`, "POST", { answer: "confirm", schedule });
export const declineSchedule = (id: string) => send(`/api/schedules/${id}/confirm`, "POST", { answer: "decline" });
export const saveSchedule = (id: string, schedule: ScheduleDraft) => send(`/api/schedules/${id}`, "PATCH", schedule);
export const setScheduleEnabled = (id: string, enabled: boolean) => send(`/api/schedules/${id}`, "PATCH", { enabled });
export const deleteSchedule = (id: string) => send(`/api/schedules/${id}`, "DELETE");
export const runScheduleNow = (id: string) => send(`/api/schedules/${id}/run`, "POST");

export const updateWidgetNow = (id: string) => send(`/api/widgets/${id}/refresh`, "POST");
export const saveWidgetSchedule = (id: string, change: { rule?: ScheduleRule; timezone?: string; enabled?: boolean; announce?: boolean }) =>
  send<{ widget: WidgetRecord; message: string | null }>(`/api/widgets/${id}/schedule`, "PATCH", change);
