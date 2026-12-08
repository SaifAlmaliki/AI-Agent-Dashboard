// Server-only: calls rca-api with a freshly minted token. Import from Server Components and route handlers, never from client components.
import type { AuthUser } from "@/lib/auth/users";
import type { components, paths } from "./api-types";
import { mintRcaToken } from "./token";

export type RcaResult<T> = { ok: true; data: T } | { ok: false; status: number };

type GetPath = keyof paths;
type Json<P extends GetPath> = paths[P] extends { get: { responses: { 200: { content: { "application/json": infer R } } } } } ? R : never;
type Query<P extends GetPath> = paths[P] extends { get: { parameters: { query?: infer Q } } } ? NonNullable<Q> : never;

export type RcaMeta = components["schemas"]["Meta"];

const TIMEOUT_MS = 5000;

/** GET/etc. against rca-api. Missing config, network errors and timeouts all come back as status 503. */
export async function rcaFetch<T>(path: string, user: Pick<AuthUser, "id" | "name" | "role">, init: RequestInit = {}): Promise<RcaResult<T>> {
  const base = process.env.RCA_API_URL?.replace(/\/+$/, "");
  if (!base) return { ok: false, status: 503 };
  try {
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");
    headers.set("Authorization", `Bearer ${mintRcaToken(user)}`);
    const response = await fetch(`${base}${path}`, {
      ...init,
      headers,
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!response.ok) return { ok: false, status: response.status };
    return { ok: true, data: (await response.json()) as T };
  } catch {
    return { ok: false, status: 503 };
  }
}

function withQuery(path: string, query?: object) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `${path}?${text}` : path;
}

type User = Pick<AuthUser, "id" | "name" | "role">;

export const getMeta = (user: User) => rcaFetch<Json<"/v1/meta">>("/v1/meta", user);
export const getAssets = (user: User) => rcaFetch<Json<"/v1/assets">>("/v1/assets", user);
export const getStacker = (user: User, stacker: number) => rcaFetch<Json<"/v1/assets/{stacker}">>(`/v1/assets/${stacker}`, user);
export const getTags = (user: User, asset: string) => rcaFetch<Json<"/v1/tags">>(withQuery("/v1/tags", { asset }), user);
export const getSeries = (user: User, params: Query<"/v1/series">) => rcaFetch<Json<"/v1/series">>(withQuery("/v1/series", params), user);
export const getAlarms = (user: User, params: Query<"/v1/alarms"> = {}) => rcaFetch<Json<"/v1/alarms">>(withQuery("/v1/alarms", params), user);
export const getAlarmsPerStacker = (user: User, hours?: number) =>
  rcaFetch<Json<"/v1/alarms/per-stacker">>(withQuery("/v1/alarms/per-stacker", { hours }), user);
export const getTopAlarms = (user: User, params: Query<"/v1/alarms/top"> = {}) =>
  rcaFetch<Json<"/v1/alarms/top">>(withQuery("/v1/alarms/top", params), user);
export const getStops = (user: User, params: Query<"/v1/stops"> = {}) => rcaFetch<Json<"/v1/stops">>(withQuery("/v1/stops", params), user);
export const getIncidents = (user: User, params: Query<"/v1/incidents"> = {}) =>
  rcaFetch<Json<"/v1/incidents">>(withQuery("/v1/incidents", params), user);
export const getIncident = (user: User, id: string, params: Query<"/v1/incidents/{id}"> = {}) =>
  rcaFetch<Json<"/v1/incidents/{id}">>(withQuery(`/v1/incidents/${encodeURIComponent(id)}`, params), user);
export const getAnomalies = (user: User, params: Query<"/v1/anomalies"> = {}) =>
  rcaFetch<Json<"/v1/anomalies">>(withQuery("/v1/anomalies", params), user);
