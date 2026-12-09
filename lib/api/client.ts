// Server-only: the one typed client for rca-api. Import from Server Components, Server Actions and route handlers, never from client components.
import { GENERIC_DETAIL, UNREACHABLE_DETAIL, UNREACHABLE_MESSAGE } from "./messages.ts";
import type { paths } from "./types.ts";

type Method = "get" | "post" | "patch" | "put" | "delete";
type Success = 200 | 201 | 202 | 204;

type Op<P extends keyof paths, M extends Method> = NonNullable<paths[P][M]>;

/** Paths that have an operation for the method. */
export type PathsFor<M extends Method> = {
  [P in keyof paths]: paths[P][M] extends undefined ? never : P;
}[keyof paths];

export type PathParams<P extends keyof paths, M extends Method> =
  Op<P, M> extends { parameters: { path?: infer X } } ? NonNullable<X> : never;

export type QueryOf<P extends keyof paths, M extends Method> =
  Op<P, M> extends { parameters: { query?: infer Q } } ? NonNullable<Q> : never;

export type BodyOf<P extends keyof paths, M extends Method> =
  Op<P, M> extends { requestBody?: infer R }
    ? [NonNullable<R>] extends [never]
      ? never
      : NonNullable<R> extends { content: { "application/json": infer B } }
        ? B
        : never
    : never;

export type ResponseOf<P extends keyof paths, M extends Method> =
  Op<P, M> extends { responses: infer R }
    ? {
        [C in keyof R & Success]: R[C] extends { content: { "application/json": infer J } } ? J : undefined;
      }[keyof R & Success]
    : never;

export type ApiAuth = { bearer: string };
export type ApiFailure = { ok: false; status: number; code: string; detail: string };
export type ApiResult<T> = { ok: true; data: T } | ApiFailure;

const DEFAULT_TIMEOUT_MS = 10_000;
const UNREACHABLE: ApiFailure = { ok: false, status: 503, code: "unreachable", detail: UNREACHABLE_DETAIL };

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;

  constructor(failure: ApiFailure) {
    super(failure.detail);
    this.name = "ApiError";
    this.status = failure.status;
    this.code = failure.code;
    this.detail = failure.detail;
  }
}

export function expectOk<T>(result: ApiResult<T>): T {
  if (!result.ok) throw new ApiError(result);
  return result.data;
}

/** The text a form or toast shows for a failure: rca-api's own message, or a retry hint when it can't be reached. */
export function userMessage(failure: Pick<ApiFailure, "status" | "detail">): string {
  return failure.status === 503 ? UNREACHABLE_MESSAGE : failure.detail;
}

/** rca-api answers 422 for a body its models refuse; the route or form shows today's 400 `message` for it. Any other result passes through. */
export function asBadRequest<T>(result: ApiResult<T>, message: string): ApiResult<T> {
  return result.ok || result.status !== 422 ? result : { ...result, status: 400, detail: message };
}

export type TryApi<T> = { ok: true; value: T } | { ok: false; message: string; status: number };

/** Runs `load`. An `ApiError` becomes `{ ok: false, message, status }` (`message` = `userMessage`); other errors are rethrown. */
export async function tryApi<T>(load: () => Promise<T>): Promise<TryApi<T>> {
  try {
    return { ok: true, value: await load() };
  } catch (error) {
    if (error instanceof ApiError) return { ok: false, message: userMessage(error), status: error.status };
    throw error;
  }
}

/** For route handlers: the value, or the ready JSON `Response` (the ApiError's status, a readable `error`). */
export async function orFailure<T>(load: () => Promise<T>): Promise<T | Response> {
  const result = await tryApi(load);
  if (result.ok) return result.value;
  return Response.json({ error: result.message }, { status: result.status, headers: { "Cache-Control": "no-store" } });
}

/** For pages that must render without rca-api (sign-in, landing): null when it can't be reached (503); any other ApiError is rethrown. */
export async function nullOnApiError<T>(load: () => Promise<T | null>): Promise<T | null> {
  try {
    return await load();
  } catch (error) {
    if (error instanceof ApiError && error.status === 503) return null;
    throw error;
  }
}

function buildPath(path: string, params: object | undefined, query: object | undefined) {
  const values = (params ?? {}) as Record<string, unknown>;
  const filled = path.replace(/\{(\w+)\}/g, (_, name: string) => encodeURIComponent(String(values[name])));
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null) continue;
    for (const item of Array.isArray(value) ? value : [value]) search.append(key, String(item));
  }
  const text = search.toString();
  return `${filled}${text ? `?${text}` : ""}`;
}

async function failureOf(response: Response): Promise<ApiFailure> {
  try {
    const body = (await response.json()) as { detail?: unknown; code?: unknown };
    if (typeof body.detail === "string" && typeof body.code === "string") {
      return { ok: false, status: response.status, code: body.code, detail: body.detail };
    }
  } catch {
    // not our error body
  }
  return { ok: false, status: response.status, code: `http_${response.status}`, detail: GENERIC_DETAIL };
}

/**
 * The untyped call under `api()`, for a path that is only known at run time (the plant BFF's allowlisted `/v1/*` reads,
 * `lib/rca/client.ts`). `target` is the path with its query string. Same answers as `api()`: data, rca-api's `{detail, code}`,
 * or 503 `unreachable` for a missing RCA_API_URL, a network error and a timeout.
 */
export async function apiRequest(
  auth: ApiAuth | null,
  method: Method,
  target: string,
  init: { body?: unknown; timeoutMs?: number } = {},
): Promise<ApiResult<unknown>> {
  const base = process.env.RCA_API_URL?.replace(/\/+$/, "");
  if (!base) return UNREACHABLE;
  try {
    const headers = new Headers({ Accept: "application/json" });
    if (auth) headers.set("Authorization", `Bearer ${auth.bearer}`);
    if (init.body !== undefined) headers.set("Content-Type", "application/json");
    const response = await fetch(`${base}${target}`, {
      method: method.toUpperCase(),
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      cache: "no-store",
      signal: AbortSignal.timeout(init.timeoutMs ?? DEFAULT_TIMEOUT_MS),
    });
    if (!response.ok) return await failureOf(response);
    return { ok: true, data: response.status === 204 ? undefined : await response.json() };
  } catch {
    return UNREACHABLE;
  }
}

/** Calls rca-api, typed by the generated contract. See `apiRequest` for the failures. */
export async function api<M extends Method, P extends PathsFor<M>>(
  auth: ApiAuth | null,
  method: M,
  path: P,
  init: {
    params?: PathParams<P, M>;
    query?: QueryOf<P, M>;
    body?: BodyOf<P, M>;
    timeoutMs?: number;
  } = {},
): Promise<ApiResult<ResponseOf<P, M>>> {
  const result = await apiRequest(auth, method, buildPath(path, init.params, init.query), init);
  return result as ApiResult<ResponseOf<P, M>>;
}