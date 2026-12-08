import { getBrowserbase, isBrowserAvailable } from "@/lib/agent-runtime/browser/lease";

const STARTING = "starting";
const RETRY_AFTER_MS = 1000;

/**
 * Removes an agent's cloud-browser login at Browserbase: releases a live session, then deletes the context.
 * Returns false when the context couldn't be deleted (the failure is logged).
 */
export async function forgetBrowser(browser: { contextId: string; sessionId: string | null }): Promise<boolean> {
  if (!isBrowserAvailable()) {
    console.error("Cloud browser context left behind: the API key isn't set");
    return false;
  }
  if (browser.sessionId && browser.sessionId !== STARTING) {
    await getBrowserbase()
      .sessions.update(browser.sessionId, { status: "REQUEST_RELEASE" })
      .catch((err) =>
        console.error("Cloud browser session release failed while removing a login", {
          status: (err as { status?: unknown })?.status,
        }),
      );
  }
  const remove = () => getBrowserbase().contexts.delete(browser.contextId);
  try {
    await remove();
    return true;
  } catch {
    // A session can still be closing. One more try, then leave a log.
    await new Promise((resolve) => setTimeout(resolve, RETRY_AFTER_MS));
    return remove().then(
      () => true,
      (err) => {
        console.error("Cloud browser context delete failed", { status: (err as { status?: unknown })?.status });
        return false;
      },
    );
  }
}
