import { api, expectOk, orFailure } from "@/lib/api/client";
import { routeSession } from "@/lib/session";

const NO_STORE = { "Cache-Control": "no-store" };

/** A fresh 60 s stream token from rca-api plus the public WebSocket URL, for the browser to open the live stream itself. */
export async function GET() {
  const session = await routeSession();
  if (session instanceof Response) return session;

  const url = process.env.RCA_WS_PUBLIC_URL;
  if (!url) return Response.json({ error: "The live stream isn't configured." }, { status: 503, headers: NO_STORE });

  const minted = await orFailure(async () => expectOk(await api(session.auth, "post", "/v1/auth/stream-token")));
  if (minted instanceof Response) return minted;
  return Response.json({ token: minted.token, url }, { headers: NO_STORE });
}
