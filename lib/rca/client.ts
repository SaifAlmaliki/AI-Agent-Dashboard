// Server-only: calls rca-api for the plant pages with the signed-in user's bearer. Import from Server Components and route handlers, never from client components.
import { apiRequest, type ApiAuth } from "../api/client.ts";
import type { components, paths } from "../api/types.ts";

export type RcaResult<T> = { ok: true; data: T } | { ok: false; status: number };

type GetPath = keyof paths;
type Json<P extends GetPath> = paths[P] extends { get: { responses: { 200: { content: { "application/json": infer R } } } } } ? R : never;
type Query<P extends GetPath> = paths[P] extends { get: { parameters: { query?: infer Q } } } ? NonNullable<Q> : never;

export type RcaMeta = components["schemas"]["Meta"];

const TIMEOUT_MS = 5000;

/** GET against rca-api. Missing config, network errors and timeouts all come back as status 503. */
export async function rcaFetch<T>(path: string, auth: ApiAuth): Promise<RcaResult<T>> {
  const result = await apiRequest(auth, "get", path, { timeoutMs: TIMEOUT_MS });
  return result.ok ? { ok: true, data: result.data as T } : { ok: false, status: result.status };
}

function withQuery(path: string, query?: object) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `${path}?${text}` : path;
}

export const getMeta = (auth: ApiAuth) => rcaFetch<Json<"/v1/meta">>("/v1/meta", auth);
export const getAssets = (auth: ApiAuth) => rcaFetch<Json<"/v1/assets">>("/v1/assets", auth);
export const getStacker = (auth: ApiAuth, stacker: number) => rcaFetch<Json<"/v1/assets/{stacker}">>(`/v1/assets/${stacker}`, auth);
export const getTags = (auth: ApiAuth, asset: string) => rcaFetch<Json<"/v1/tags">>(withQuery("/v1/tags", { asset }), auth);
export const getSeries = (auth: ApiAuth, params: Query<"/v1/series">) => rcaFetch<Json<"/v1/series">>(withQuery("/v1/series", params), auth);
export const getAlarms = (auth: ApiAuth, params: Query<"/v1/alarms"> = {}) => rcaFetch<Json<"/v1/alarms">>(withQuery("/v1/alarms", params), auth);
export const getAlarmsPerStacker = (auth: ApiAuth, hours?: number) =>
  rcaFetch<Json<"/v1/alarms/per-stacker">>(withQuery("/v1/alarms/per-stacker", { hours }), auth);
export const getTopAlarms = (auth: ApiAuth, params: Query<"/v1/alarms/top"> = {}) =>
  rcaFetch<Json<"/v1/alarms/top">>(withQuery("/v1/alarms/top", params), auth);
export const getIncidents = (auth: ApiAuth, params: Query<"/v1/incidents"> = {}) =>
  rcaFetch<Json<"/v1/incidents">>(withQuery("/v1/incidents", params), auth);
export const getIncident = (auth: ApiAuth, id: string, params: Query<"/v1/incidents/{id}"> = {}) =>
  rcaFetch<Json<"/v1/incidents/{id}">>(withQuery(`/v1/incidents/${encodeURIComponent(id)}`, params), auth);
export const getAnomalies = (auth: ApiAuth, params: Query<"/v1/anomalies"> = {}) =>
  rcaFetch<Json<"/v1/anomalies">>(withQuery("/v1/anomalies", params), auth);
