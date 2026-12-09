import { NextResponse, type NextRequest } from "next/server";
import { SESSION_COOKIE } from "@/lib/auth-constants";

// Optimistic check only (cookie present). Pages validate the session with rca-api; it slides the
// session in the database, this refresh keeps the browser cookie in step.
export function proxy(request: NextRequest) {
  // No rca-api configured: everything goes to the home page, which says the service isn't set up.
  if (!process.env.RCA_API_URL) return NextResponse.redirect(new URL("/", request.url));

  const { pathname } = request.nextUrl;
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  const needsSession = pathname.startsWith("/dashboard") || pathname.startsWith("/change-password");
  if (needsSession && !token) return NextResponse.redirect(new URL("/sign-in", request.url));

  const response = NextResponse.next();
  // Keep the browser cookie alive while the user is active; the database decides validity.
  if (token) {
    response.cookies.set(SESSION_COOKIE, token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      maxAge: 7 * 24 * 60 * 60,
    });
  }
  return response;
}

export const config = {
  matcher: ["/dashboard/:path*", "/sign-in", "/change-password"],
};
