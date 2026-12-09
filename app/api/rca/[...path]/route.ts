import { apiRequest, expectOk, orFailure, type ApiAuth } from "@/lib/api/client";
import { parseProxyPath, prepareDismiss } from "@/lib/rca/proxy-path";
import { routeSession } from "@/lib/session";

type Params = { params: Promise<{ path: string[] }> };

const NO_STORE = { "Cache-Control": "no-store" };

function fail(error: string, status: number) {
  return Response.json({ error }, { status, headers: NO_STORE });
}

/** Sends one request to rca-api with the session bearer and hands the answer back (`{ error }` with rca-api's status on a failure); the browser's cookies and headers are never forwarded. */
async function forward(auth: ApiAuth, path: string, init: { method: "get" | "post"; search?: string; body?: unknown }) {
  const data = await orFailure(async () => expectOk(await apiRequest(auth, init.method, `/v1/${path}${init.search ?? ""}`, { body: init.body, timeoutMs: 5000 })));
  return data instanceof Response ? data : Response.json(data, { headers: NO_STORE });
}

/**
 * Proxy to rca-api for client components. Reads: only the allowlisted `/v1/*` paths. The single write is POST
 * `incidents/<uuid>/dismiss` (twin database only; the plant stays read-only).
 */
export async function GET(request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const path = parseProxyPath((await params).path ?? []);
  if (!path) return fail("Not found.", 404);

  return forward(session.auth, path, { method: "get", search: new URL(request.url).search });
}

export async function POST(request: Request, { params }: Params) {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const dismissal = await prepareDismiss(request, (await params).path ?? []);
  if (!dismissal.ok) return fail(dismissal.error, dismissal.status);

  return forward(session.auth, dismissal.path, { method: "post", body: dismissal.json });
}

function methodNotAllowed() {
  return new Response(null, { status: 405, headers: { Allow: "GET, POST", ...NO_STORE } });
}

export const PUT = methodNotAllowed;
export const PATCH = methodNotAllowed;
export const DELETE = methodNotAllowed;
