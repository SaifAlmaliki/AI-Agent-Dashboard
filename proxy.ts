import { NextResponse, type NextRequest } from "next/server";
import { SESSION_COOKIE } from "@/lib/auth-constants";

// Optimistic check only (cookie present). Pages validate the session server-side.
export function proxy(request: NextRequest) {
  // Not set up yet (no Auth): the home page runs first-time setup.
  if (!process.env.AUTH_URL) return NextResponse.redirect(new URL("/", request.url));
  const isDashboard = request.nextUrl.pathname.startsWith("/dashboard");
  if (isDashboard && !request.cookies.has(SESSION_COOKIE)) {
    const url = new URL("/sign-in", request.url);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*", "/sign-in", "/sign-up"],
};
