import { mintRcaToken } from "@/lib/rca/token";
import { getSession } from "@/lib/session";

const NO_STORE = { "Cache-Control": "no-store" };

/** A fresh 60 s token plus the public WebSocket URL, for the browser to open the live stream itself. */
export async function GET() {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401, headers: NO_STORE });

  const url = process.env.RCA_WS_PUBLIC_URL;
  if (!url) return Response.json({ error: "The live stream isn't configured." }, { status: 503, headers: NO_STORE });

  try {
    return Response.json({ token: mintRcaToken(session.user), url }, { headers: NO_STORE });
  } catch {
    return Response.json({ error: "The live stream isn't configured." }, { status: 503, headers: NO_STORE });
  }
}
