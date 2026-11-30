import { randomBytes } from "node:crypto";
import { NextResponse, type NextRequest } from "next/server";
import { SETUP_STATE_COOKIE, connectUrl } from "@/lib/setup/cloudhike-api";
import { isLoopbackHost } from "@/lib/setup/status";

// Sends the developer to CloudHike.dev to sign in and allow this app (first-run setup only).
export function GET(request: NextRequest) {
  if (process.env.NODE_ENV === "production" || !isLoopbackHost(request.headers.get("host"))) {
    return new NextResponse("Setup only runs locally with npm run dev.", { status: 403 });
  }
  const origin = request.nextUrl.origin;
  const state = randomBytes(24).toString("base64url");
  const url = connectUrl(origin, state);
  if (!url) return NextResponse.redirect(new URL("/setup?setup=no-connect-app", origin));

  const response = NextResponse.redirect(url);
  response.cookies.set(SETUP_STATE_COOKIE, state, {
    httpOnly: true,
    sameSite: "lax",
    path: "/api/setup/cloudhike",
    maxAge: 600,
  });
  return response;
}
