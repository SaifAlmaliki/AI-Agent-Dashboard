import { socialSignInUrl } from "@/lib/cloudhike-auth";

/** Google/GitHub start links that return to /auth/callback on this app. */
export function getSocialUrls() {
  const appUrl = (process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000").replace(/\/$/, "");
  const returnTo = `${appUrl}/auth/callback`;
  return {
    googleUrl: socialSignInUrl("google", returnTo),
    githubUrl: socialSignInUrl("github", returnTo),
  };
}
