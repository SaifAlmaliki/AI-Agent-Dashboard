import { parseProxyPath, prepareDismiss } from "@/lib/rca/proxy-path";
import { mintRcaToken } from "@/lib/rca/token";
import { getSession, sessionOrFailure } from "@/lib/session";

type Params = { params: Promise<{ path: string[] }> };
type User = NonNullable<Awaited<ReturnType<typeof getSession>>>["user"];

const NO_STORE = { "Cache-Control": "no-store" };
const UNREACHABLE = { error: "The twin service isn't reachable." };

function fail(error: string, status: number) {
  return Response.json({ error }, { status, headers: NO_STORE });
}

/** Sends one request to rca-api signed for `user` and hands the answer back; the browser's cookies and headers are never forwarded. */
async function forward(user: User, path: string, init: { method: "GET" | "POST"; search?: string; body?: string }) {
  const base = process.env.RCA_API_URL?.replace(/\/+$/, "");
  if (!base) return Response.json(UNREACHABLE, { status: 503, headers: NO_STORE });

  const headers: Record<string, string> = { Accept: "application/json", Authorization: `Bearer ${mintRcaToken(user)}` };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  try {
    const upstream = await fetch(`${base}/v1/${path}${init.search ?? ""}`, {
      method: init.method,
      headers,
      body: init.body,
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    const body = await upstream.json().catch(() => null);
    if (body === null) return fail("The twin service sent an unreadable answer.", 502);
    return Response.json(body, { status: upstream.status, headers: NO_STORE });
  } catch {
    return Response.json(UNREACHABLE, { status: 503, headers: NO_STORE });
  }
}

/**
 * Proxy to rca-api for client components. Reads: only the allowlisted `/v1/*` paths. The single write is POST
 * `incidents/<uuid>/dismiss` (twin database only; the plant stays read-only).
 */
export async function GET(request: Request, { params }: Params) {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  if (!session) return fail("Please sign in again.", 401);

  const path = parseProxyPath((await params).path ?? []);
  if (!path) return fail("Not found.", 404);

  return forward(session.user, path, { method: "GET", search: new URL(request.url).search });
}

export async function POST(request: Request, { params }: Params) {
  const session = await sessionOrFailure();
  if (session instanceof Response) return session;
  if (!session) return fail("Please sign in again.", 401);

  const dismissal = await prepareDismiss(request, (await params).path ?? []);
  if (!dismissal.ok) return fail(dismissal.error, dismissal.status);

  return forward(session.user, dismissal.path, { method: "POST", body: JSON.stringify(dismissal.json) });
}

function methodNotAllowed() {
  return new Response(null, { status: 405, headers: { Allow: "GET, POST", ...NO_STORE } });
}

export const PUT = methodNotAllowed;
export const PATCH = methodNotAllowed;
export const DELETE = methodNotAllowed;
