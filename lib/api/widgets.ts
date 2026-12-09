// Server-only: the widget endpoints of rca-api. Import from Server Components, route handlers and the agent runtime.
import { api, ApiError, asBadRequest, expectOk, type ApiAuth, type ApiResult } from "./client.ts";
import type { components } from "./types.ts";
import type { WidgetRecord } from "../widgets/spec.ts";
import type { WidgetBox } from "../widgets/layout.ts";

export type WidgetDetail = components["schemas"]["WidgetDetail"];
export type WidgetChanges = components["schemas"]["PatchWidgetIn"];
export type WidgetScope = { agentId?: string; dashboardId?: string };

export const MISSING_WIDGET = "This widget no longer exists.";
export const INVALID_SETTINGS = "Some of those settings aren't valid.";
export const INVALID_LAYOUT = "That layout isn't valid.";
export const CANT_COPY = "That widget can't be copied.";

/** What rca-api sends is the stored JSON; its keys (themes, icons, forms) are text there and the web app's lists narrow them. */
const asRecord = (widget: components["schemas"]["WidgetRecord"]) => widget as unknown as WidgetRecord;

/** The user's active widgets, newest first, from one agent and/or on one dashboard. Throws an ApiError when rca-api can't answer (wrap in `tryApi`). */
export async function listWidgets(auth: ApiAuth, scope: WidgetScope): Promise<WidgetRecord[]> {
  return expectOk(await api(auth, "get", "/v1/widgets", { query: scope })).map(asRecord);
}

/** One widget with everything an agent reads, in any status; a malformed, foreign or other agent's id is `undefined`. Throws an ApiError when rca-api can't answer. */
export async function getWidget(auth: ApiAuth, id: string): Promise<WidgetDetail | undefined> {
  const result = await api(auth, "get", "/v1/widgets/{id}", { params: { id } });
  if (result.ok) return result.data;
  if (result.status === 404) return undefined;
  throw new ApiError(result);
}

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

/** The box a copy goes into (none without one), out of a duplicate body. rca-api checks it. */
export const layoutFromBody = (raw: unknown): WidgetBox | null => (isObject(raw) ? ((raw.layout ?? null) as WidgetBox | null) : null);

/** The widgets and their boxes out of a layout body, or null when it has no list. rca-api checks what's inside. */
export const itemsFromBody = (raw: unknown): { id: string; box: WidgetBox }[] | null =>
  isObject(raw) && Array.isArray(raw.items) ? (raw.items as { id: string; box: WidgetBox }[]) : null;
