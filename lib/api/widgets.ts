// Server-only: the widget endpoints of rca-api. Import from Server Components, route handlers and the agent runtime.
import { api, ApiError, asBadRequest, expectOk, type ApiAuth, type ApiResult } from "./client.ts";
import type { components } from "./types.ts";
import type { ScheduleRule } from "../schedules/rule.ts";
import type { WidgetBox } from "../widgets/layout.ts";
import type { WidgetData, WidgetDesign, WidgetEditField, WidgetRecord } from "../widgets/spec.ts";

type Schemas = components["schemas"];

/** A widget with everything an agent reads; the stored JSON is typed as the web app's models (see `asRecord`). */
export type WidgetDetail = Omit<Schemas["WidgetDetail"], "data" | "design" | "proposedDesigns" | "schedule"> & {
  data: WidgetData;
  design: WidgetDesign | null;
  proposedDesigns: WidgetDesign[];
  schedule: ScheduleRule | null;
};
export type WidgetChanges = Schemas["PatchWidgetIn"];
export type WidgetScope = { agentId?: string; dashboardId?: string };
export type WidgetProposalInput = Omit<Schemas["ProposeWidgetIn"], "data" | "designs" | "schedule" | "edit"> & {
  data: WidgetData;
  designs: WidgetDesign[];
  schedule: ScheduleRule | null;
  edit?: { widgetId: string; fields: WidgetEditField[] };
};
export type ScheduleChange = { rule?: ScheduleRule; timezone?: string; enabled?: boolean };

export const MISSING_WIDGET = "This widget no longer exists.";
export const INVALID_SETTINGS = "Some of those settings aren't valid.";
export const INVALID_LAYOUT = "That layout isn't valid.";
export const CANT_COPY = "That widget can't be copied.";
export const DESIGN_UNAVAILABLE = "That design isn't available.";
/** What rca-api says for a proposal that isn't there (or has no such design); the select route needs the proposal first and answers it itself. */
export const DESIGNS_GONE = "These designs are no longer available. Ask the agent to make new ones.";
export const INVALID_SCHEDULE = "Please check the schedule's details.";

/** What rca-api sends is the stored JSON; its keys (themes, icons, forms) are text there and the web app's lists narrow them. */
const asRecord = (widget: Schemas["WidgetRecord"]) => widget as unknown as WidgetRecord;

/** The user's active widgets, newest first, from one agent and/or on one dashboard. Throws an ApiError when rca-api can't answer (wrap in `tryApi`). */
export async function listWidgets(auth: ApiAuth, scope: WidgetScope): Promise<WidgetRecord[]> {
  return expectOk(await api(auth, "get", "/v1/widgets", { query: scope })).map(asRecord);
}

/** One widget with everything an agent reads, in any status; a malformed, foreign or other agent's id is `undefined`. Throws an ApiError when rca-api can't answer. */
export async function getWidget(auth: ApiAuth, id: string): Promise<WidgetDetail | undefined> {
  const result = await api(auth, "get", "/v1/widgets/{id}", { params: { id } });
  if (result.ok) return result.data as unknown as WidgetDetail;
  if (result.status === 404) return undefined;
  throw new ApiError(result);
}

/**
 * Saves designs for the user to pick from on a chat card; `edit` makes the pick change that widget instead. The
 * answer carries rca-api's own failures: 409 `limit_reached` (the agent has the most widgets it can have) and 400 `bad_schedule`.
 */
export async function proposeWidget(auth: ApiAuth, agentId: string, proposal: WidgetProposalInput): Promise<ApiResult<{ id: string }>> {
  return api(auth, "post", "/v1/agents/{id}/widget-proposals", { params: { id: agentId }, body: proposal as unknown as Schemas["ProposeWidgetIn"] });
}

/**
 * The user picked design `design` of a proposal; `resolvedDesign` is that design with its form settled for the data it will show
 * (`chosenDesign`). A new widget goes on `dashboardId` at Medium. Of two picks of one proposal exactly one wins, the other is 409.
 */
export async function selectWidgetDesign(
  auth: ApiAuth,
  id: string,
  pick: { design: number; resolvedDesign: WidgetDesign; dashboardId?: string },
): Promise<ApiResult<{ kind: "added" | "edited"; widget: WidgetRecord }>> {
  const body = pick as unknown as Schemas["SelectDesignIn"];
  const result = asBadRequest(await api(auth, "post", "/v1/widgets/{id}/select", { params: { id }, body }), DESIGN_UNAVAILABLE);
  return result.ok ? { ok: true, data: { kind: result.data.kind, widget: asRecord(result.data.widget) } } : result;
}

/** Puts new data on an active widget. `appendSeries` adds the chart's points to its history. False when the widget is gone (deleted since it was read); throws an ApiError when rca-api refuses otherwise or can't answer. */
export async function writeWidgetData(auth: ApiAuth, id: string, data: WidgetData, options: { isPrivate: boolean; appendSeries: boolean }): Promise<boolean> {
  const body = { data, ...options } as unknown as Schemas["WriteDataIn"];
  const result = await api(auth, "post", "/v1/widgets/{id}/data", { params: { id }, body });
  if (result.ok) return true;
  if (result.status === 404) return false;
  throw new ApiError(result);
}

/** Changes when a widget updates, or pauses or resumes it. `moved` and `enabledChanged` say what happened, for the message to the chat. */
export async function changeWidgetSchedule(
  auth: ApiAuth,
  id: string,
  change: ScheduleChange,
): Promise<ApiResult<{ widget: WidgetRecord; moved: boolean; enabledChanged: boolean }>> {
  const result = asBadRequest(await api(auth, "patch", "/v1/widgets/{id}/schedule", { params: { id }, body: change as Schemas["PatchScheduleIn"] }), INVALID_SCHEDULE);
  return result.ok ? { ok: true, data: { ...result.data, widget: asRecord(result.data.widget) } } : result;
}

/** The Update now button: queues an update for rca-jobs to run. `queued` is false when one is already going. */
export const refreshWidget = (auth: ApiAuth, id: string) => api(auth, "post", "/v1/widgets/{id}/refresh", { params: { id } });

/** The size, the restyling (`appearance: null` goes back to the design as picked) or the lock. A refused body is today's 400 message. */
export async function updateWidget(auth: ApiAuth, id: string, changes: WidgetChanges): Promise<ApiResult<WidgetRecord>> {
  const result = asBadRequest(await api(auth, "patch", "/v1/widgets/{id}", { params: { id }, body: changes }), INVALID_SETTINGS);
  return result.ok ? { ok: true, data: asRecord(result.data) } : result;
}

export const deleteWidget = (auth: ApiAuth, id: string) => api(auth, "delete", "/v1/widgets/{id}", { params: { id } });

/** A copy on the same dashboard, into `layout` or the original's size. 409 `limit_reached`: the agent has as many widgets as it can keep. */
export async function duplicateWidget(auth: ApiAuth, id: string, layout: WidgetBox | null): Promise<ApiResult<WidgetRecord>> {
  const result = asBadRequest(await api(auth, "post", "/v1/widgets/{id}/duplicate", { params: { id }, body: { layout } }), CANT_COPY);
  return result.ok ? { ok: true, data: asRecord(result.data) } : result;
}

/** Saves where a dashboard's widgets sit, after a drag or a resize. Ids that aren't the user's widgets on it are ignored. */
export async function saveLayout(auth: ApiAuth, dashboardId: string, items: { id: string; box: WidgetBox }[]) {
  return asBadRequest(await api(auth, "put", "/v1/dashboards/{id}/layout", { params: { id: dashboardId }, body: { items } }), INVALID_LAYOUT);
}

const isObject = (raw: unknown): raw is Record<string, unknown> => typeof raw === "object" && raw !== null && !Array.isArray(raw);

/** The changes out of a PATCH body, or null when it isn't an object. rca-api checks what's inside. */
export const changesFromBody = (raw: unknown): WidgetChanges | null => (isObject(raw) ? (raw as WidgetChanges) : null);

/** The change (the rule, timezone and pause switch) out of a schedule PATCH body, and whether the agent should be told; null when it isn't an object. rca-api checks what's inside. */
export function scheduleChangeFromBody(raw: unknown): { change: ScheduleChange; announce: boolean } | null {
  if (!isObject(raw)) return null;
  const { rule, timezone, enabled } = raw as ScheduleChange;
  return { change: { rule, timezone, enabled }, announce: raw.announce === true };
}

/** The box a copy goes into (none without one), out of a duplicate body. rca-api checks it. */
export const layoutFromBody = (raw: unknown): WidgetBox | null => (isObject(raw) ? ((raw.layout ?? null) as WidgetBox | null) : null);

/** The widgets and their boxes out of a layout body, or null when it has no list. rca-api checks what's inside. */
export const itemsFromBody = (raw: unknown): { id: string; box: WidgetBox }[] | null =>
  isObject(raw) && Array.isArray(raw.items) ? (raw.items as { id: string; box: WidgetBox }[]) : null;
