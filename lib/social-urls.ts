import { socialSignInUrl } from "@/lib/cloudhike-auth";

/** Google/GitHub start links that return to /auth/callback on this app. */
export function getSocialUrls() {
  const appUrl = (process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000").replace(/\/$/, "");
  const returnTo = `${appUrl}/auth/callback`;
  // Missing during `next build` when the host has not injected Auth yet. The auth layout
  // sends those visitors home; don't fail the whole deploy by throwing here.
  if (!process.env.AUTH_URL) return { googleUrl: "", githubUrl: "" };
  return {
    googleUrl: socialSignInUrl("google", returnTo),
    githubUrl: socialSignInUrl("github", returnTo),
  };
}
