import { parseProxyPath } from "@/lib/rca/proxy-path";
import { mintRcaToken } from "@/lib/rca/token";
import { getSession } from "@/lib/session";

type Params = { params: Promise<{ path: string[] }> };

const NO_STORE = { "Cache-Control": "no-store" };
const UNREACHABLE = { error: "The twin service isn't reachable." };

/**
 * Read-only proxy to rca-api for client components. Only the allowlisted `/v1/*` reads go through, signed with a token minted
 * for the signed-in user; the browser's cookies and headers are never forwarded.
 */
export async function GET(request: Request, { params }: Params) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401, headers: NO_STORE });

  const path = parseProxyPath((await params).path ?? []);
  if (!path) return Response.json({ error: "Not found." }, { status: 404, headers: NO_STORE });

  const base = process.env.RCA_API_URL?.replace(/\/+$/, "");
  if (!base) return Response.json(UNREACHABLE, { status: 503, headers: NO_STORE });

  try {
    const upstream = await fetch(`${base}/v1/${path}${new URL(request.url).search}`, {
      headers: { Accept: "application/json", Authorization: `Bearer ${mintRcaToken(session.user)}` },
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    const body = await upstream.json().catch(() => null);
    if (body === null) return Response.json({ error: "The twin service sent an unreadable answer." }, { status: 502, headers: NO_STORE });
    return Response.json(body, { status: upstream.status, headers: NO_STORE });
  } catch {
    return Response.json(UNREACHABLE, { status: 503, headers: NO_STORE });
  }
}

function methodNotAllowed() {
  return new Response(null, { status: 405, headers: { Allow: "GET", ...NO_STORE } });
}

export const POST = methodNotAllowed;
export const PUT = methodNotAllowed;
export const PATCH = methodNotAllowed;
export const DELETE = methodNotAllowed;
