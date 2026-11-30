import { timingSafeEqual } from "node:crypto";
import { NextResponse, type NextRequest } from "next/server";
import { SETUP_STATE_COOKIE, SETUP_TOKEN_COOKIE, exchangeCode } from "@/lib/setup/cloudhike-api";
import { isLoopbackHost } from "@/lib/setup/status";

// CloudHike.dev redirects here after the developer clicks Allow (or Cancel).
export async function GET(request: NextRequest) {
  if (process.env.NODE_ENV === "production" || !isLoopbackHost(request.headers.get("host"))) {
    return new NextResponse("Setup only runs locally with npm run dev.", { status: 403 });
  }
  const origin = request.nextUrl.origin;
  const params = request.nextUrl.searchParams;
  const back = (setup: string) => {
    const response = NextResponse.redirect(new URL(`/setup?setup=${setup}`, origin));
    response.cookies.delete({ name: SETUP_STATE_COOKIE, path: "/api/setup/cloudhike" });
    return response;
  };

  const expected = request.cookies.get(SETUP_STATE_COOKIE)?.value ?? "";
  const state = params.get("state") ?? "";
  const stateOk =
    expected.length > 0 &&
    expected.length === state.length &&
    timingSafeEqual(Buffer.from(expected), Buffer.from(state));
  if (!stateOk) return back("state-mismatch");
  if (params.get("error")) return back("cancelled");

  const code = params.get("code");
  if (!code) return back("failed");

  try {
    const token = await exchangeCode(code, origin);
    const response = back("connected");
    response.cookies.set(SETUP_TOKEN_COOKIE, token, {
      httpOnly: true,
      sameSite: "lax",
      path: "/",
      maxAge: 60 * 60 * 2,
    });
    return response;
  } catch (error) {
    console.error("[setup] CloudHike token exchange failed:", error);
    return back("failed");
  }
}
