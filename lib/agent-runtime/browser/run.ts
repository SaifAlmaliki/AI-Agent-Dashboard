import type { Stagehand } from "@browserbasehq/stagehand";
import { BrowserBusyError, closeSession, openSession, type BrowserOwner } from "@/lib/agent-runtime/browser/lease";
import { registrableHost } from "@/lib/agent-runtime/browser/hosts";
import { activePage, browserModelName, connectStagehand } from "@/lib/agent-runtime/browser/stagehand";
import { saveCurrentUrl } from "@/lib/api/browsers";
import type { ApiAuth } from "@/lib/api/client";
import { usageCount, type UsageMeter } from "@/lib/usage/meter";

const CLOSE_TIMEOUT_MS = 5_000;
const BUSY_RETRY_MS = 10_000;

/**
 * What the browser may do once a run has seen a signed-in site. Page text can try to steer the model,
 * so from then on it must not be able to carry that site's data somewhere else. Tools that reach other
 * sites turn off, and navigation is limited to signed-in sites and sites the user named.
 */
export type BrowserGuard = {
  /** True once this run has been on a signed-in site. */
  readonly onPrivateData: boolean;
  /** Records a page the browser reached. */
  note: (url: string) => void;
  /** Records that the run has read private data from somewhere other than the browser, such as a connected app. */
  notePrivateData: () => void;
  /** Whether the run may navigate here. */
  allows: (url: string) => boolean;
  setSignedInHosts: (hosts: string[]) => void;
};

export function createBrowserGuard(userHosts: string[]): BrowserGuard {
  let signedIn = new Set<string>();
  let onPrivateData = false;
  const hostOf = (url: string) => registrableHost(url) ?? "";
  return {
    get onPrivateData() {
      return onPrivateData;
    },
    note(url) {
      if (signedIn.has(hostOf(url))) onPrivateData = true;
    },
    notePrivateData() {
      onPrivateData = true;
    },
    allows(url) {
      const host = hostOf(url);
      return !onPrivateData || signedIn.has(host) || userHosts.includes(host);
    },
    setSignedInHosts(hosts) {
      signedIn = new Set(hosts);
    },
  };
}

export type BrowserRun = {
  /** Runs one browser step, opening the session first if this is the run's first step. Steps never overlap. */
  step: <T>(fn: (stagehand: Stagehand) => Promise<T>) => Promise<T>;
  /**
   * Reports the page the browser ended up on, after a step that may have moved it. Pass `requestedUrl`
   * after a navigation, since a redirect to a login page on another host would otherwise hide where it started.
   */
  noteCurrentPage: (stagehand: Stagehand, requestedUrl?: string) => string;
  /** Whether this run has been to that site. */
  hasVisited: (url: string) => boolean;
  /** Ends the session if one was opened. Logins are saved as it closes. */
  close: () => Promise<void>;
};

export function createBrowserRun({
  auth,
  owner,
  usage,
  sessionSeconds,
  guard,
  waitSeconds = 0,
}: {
  /** What the lease calls rca-api with. */
  auth: ApiAuth;
  owner: BrowserOwner;
  /** Gets the browser model's tokens when the session closes. */
  usage?: UsageMeter;
  sessionSeconds: number;
  guard: BrowserGuard;
  /** How long to wait if another run has the browser. Scheduled runs can't ask anyone to try later, and an agent has only one browser. */
  waitSeconds?: number;
}): BrowserRun {
  let open: { sessionId: string; stagehand: Stagehand } | undefined;
  let closed = false;
  let queue: Promise<unknown> = Promise.resolve();
  const visited = new Set<string>();
  const hostOf = (url: string) => registrableHost(url) ?? "";

  async function openWhenFree() {
    const giveUpAt = Date.now() + waitSeconds * 1000;
    while (true) {
      try {
        return await openSession(auth, owner, "agent", sessionSeconds);
      } catch (err) {
        if (!(err instanceof BrowserBusyError) || Date.now() + BUSY_RETRY_MS > giveUpAt) throw err;
        await new Promise((resolve) => setTimeout(resolve, BUSY_RETRY_MS));
        // The run may have ended during the wait, and nothing would close a session opened after that.
        if (closed) throw err;
      }
    }
  }

  async function ensureOpen() {
    if (open) return open.stagehand;
    if (closed) throw new Error("The browser run has ended.");
    const { sessionId, signedInHosts } = await openWhenFree();
    try {
      guard.setSignedInHosts(signedInHosts);
      const stagehand = await connectStagehand(sessionId, true);
      open = { sessionId, stagehand };
      return stagehand;
    } catch (err) {
      await closeSession(auth, owner.agentId, sessionId);
      throw err;
    }
  }

  return {
    step(fn) {
      const result = queue.then(async () => fn(await ensureOpen()));
      queue = result.catch(() => {});
      return result;
    },
    noteCurrentPage(stagehand, requestedUrl) {
      const url = activePage(stagehand).url();
      guard.note(url);
      visited.add(hostOf(url));
      if (requestedUrl) visited.add(hostOf(requestedUrl));
      if (open) saveCurrentUrl(auth, owner.agentId, open.sessionId, url);
      return url;
    },
    hasVisited: (url) => visited.has(hostOf(url)),
    async close() {
      closed = true;
      // A step that's mid-flight can't be cancelled, so wait for it only briefly.
      await Promise.race([queue, new Promise((resolve) => setTimeout(resolve, CLOSE_TIMEOUT_MS))]);
      if (!open) return;
      const { sessionId, stagehand } = open;
      open = undefined;
      if (usage) await reportBrowserUsage(stagehand, usage);
      await Promise.race([
        stagehand.close().catch(() => {}),
        new Promise((resolve) => setTimeout(resolve, CLOSE_TIMEOUT_MS)),
      ]);
      await closeSession(auth, owner.agentId, sessionId);
    },
  };
}

/** Adds the tokens Stagehand's model used in this session. Stagehand doesn't count requests, so this counts none. */
async function reportBrowserUsage(stagehand: Stagehand, usage: UsageMeter) {
  try {
    const metrics = await stagehand.metrics;
    usage.add({
      kind: "browser",
      model: browserModelName(),
      requests: 0,
      inputTokens: usageCount(metrics.totalPromptTokens),
      outputTokens: usageCount(metrics.totalCompletionTokens),
      cachedTokens: usageCount(metrics.totalCachedInputTokens),
      reasoningTokens: usageCount(metrics.totalReasoningTokens),
    });
  } catch {
    // Usage is a record, not part of the run.
  }
}
