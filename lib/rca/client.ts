// Server-only: calls rca-api for the plant pages with the signed-in user's bearer. Import from Server Components and route handlers, never from client components.
import { api, type ApiAuth, type PathParams, type PathsFor, type QueryOf, type ResponseOf } from "../api/client.ts";
import type { components } from "../api/types.ts";

export type RcaResult<T> = { ok: true; data: T } | { ok: false; status: number };

export type RcaMeta = components["schemas"]["Meta"];

const TIMEOUT_MS = 5000;

/** The typed GET against rca-api. Missing config, network errors and timeouts all come back as status 503. */
async function read<P extends PathsFor<"get">>(
  auth: ApiAuth,
  path: P,
  init: { params?: PathParams<P, "get">; query?: QueryOf<P, "get"> } = {},
): Promise<RcaResult<ResponseOf<P, "get">>> {
  const result = await api(auth, "get", path, { ...init, timeoutMs: TIMEOUT_MS });
  return result.ok ? { ok: true, data: result.data } : { ok: false, status: result.status };
}

export const getMeta = (auth: ApiAuth) => read(auth, "/v1/meta");
export const getAssets = (auth: ApiAuth) => read(auth, "/v1/assets");
export const getStacker = (auth: ApiAuth, stacker: number) => read(auth, "/v1/assets/{stacker}", { params: { stacker } });
export const getTags = (auth: ApiAuth, asset: string) => read(auth, "/v1/tags", { query: { asset } });
export const getSeries = (auth: ApiAuth, query: QueryOf<"/v1/series", "get">) => read(auth, "/v1/series", { query });
export const getAlarms = (auth: ApiAuth, query: QueryOf<"/v1/alarms", "get"> = {}) => read(auth, "/v1/alarms", { query });
export const getAlarmsPerStacker = (auth: ApiAuth, hours?: number) => read(auth, "/v1/alarms/per-stacker", { query: { hours } });
export const getTopAlarms = (auth: ApiAuth, query: QueryOf<"/v1/alarms/top", "get"> = {}) => read(auth, "/v1/alarms/top", { query });
export const getIncidents = (auth: ApiAuth, query: QueryOf<"/v1/incidents", "get"> = {}) => read(auth, "/v1/incidents", { query });
export const getIncident = (auth: ApiAuth, id: string, query: QueryOf<"/v1/incidents/{id}", "get"> = {}) =>
  read(auth, "/v1/incidents/{id}", { params: { id }, query });
export const getAnomalies = (auth: ApiAuth, query: QueryOf<"/v1/anomalies", "get"> = {}) => read(auth, "/v1/anomalies", { query });