import Browserbase from "@browserbasehq/sdk";
import {
  abortLease,
  addSignedInHost as addHost,
  confirmLease,
  createBrowserRow,
  getBrowserState,
  leaseBrowser,
  releaseLease,
  signOutRow,
  type BrowserState,
  type SessionKind,
} from "../../api/browsers.ts";
import { expectOk, userMessage, type ApiAuth, type ApiResult } from "../../api/client.ts";
import { registrableHost } from "./hosts.ts";
import { BUSY_MESSAGE, STARTING, busyMessage, liveHolder, syncWaitMs } from "./lease-rules.ts";

/** A browser problem. The message is safe to show to the model and the user. */
export class BrowserError extends Error {}
/** Another run has the agent's browser, so trying again later can work. */
export class BrowserBusyError extends BrowserError {}

/** `userId` is kept for the callers' signatures. Ownership comes from the bearer, never from this field. */
export type BrowserOwner = { agentId: string; userId: string };
export type BrowserLease = { sessionId: string; liveViewUrl: string; signedInHosts: string[] };

/** The Browserbase calls the lease makes, so a test can stand in for the service. */
export type BrowserProvider = {
  createContext: () => Promise<string>;
  deleteContext: (contextId: string) => Promise<void>;
  isSessionOpen: (sessionId: string) => Promise<boolean>;
  createSession: (contextId: string, timeoutSeconds: number) => Promise<string>;
  liveViewUrl: (sessionId: string) => Promise<string>;
  releaseSession: (sessionId: string) => Promise<void>;
};

export const isBrowserAvailable = () => !!process.env.BROWSERBASE_API_KEY;

let client: Browserbase | undefined;
export function getBrowserbase(): Browserbase {
  const apiKey = process.env.BROWSERBASE_API_KEY;
  if (!apiKey) throw new BrowserError("The cloud browser isn't set up on this server.");
  client ??= new Browserbase({ apiKey });
  return client;
}

const browserbaseProvider: BrowserProvider = {
  createContext: async () => (await getBrowserbase().contexts.create({})).id,
  deleteContext: async (contextId) => void (await getBrowserbase().contexts.delete(contextId)),
  // A lease can outlive a crashed server, so the session is only really open if Browserbase says it is running.
  isSessionOpen: async (sessionId) => {
    try {
      return (await getBrowserbase().sessions.retrieve(sessionId)).status === "RUNNING";
    } catch {
      return false;
    }
  },
  createSession: async (contextId, timeoutSeconds) =>
    (await getBrowserbase().sessions.create({ api_timeout: timeoutSeconds, browserSettings: { context: { id: contextId, persist: true } } })).id,
  liveViewUrl: async (sessionId) => (await getBrowserbase().sessions.debug(sessionId)).debuggerFullscreenUrl,
  releaseSession: async (sessionId) => void (await getBrowserbase().sessions.update(sessionId, { status: "REQUEST_RELEASE" })),
};

/** The result's value, or a BrowserError saying what rca-api said (a retry hint when it can't be reached). */
function browserOk<T>(result: ApiResult<T>): T {
  if (!result.ok) throw new BrowserError(userMessage(result));
  return result.data;
}

type ReadyBrowser = BrowserState & { contextId: string };
const hasContext = (state: BrowserState): state is ReadyBrowser => !!state.contextId;

/** Returns the agent's browser state, creating its login context the first time. */
async function getOrCreateBrowser(auth: ApiAuth, { agentId }: BrowserOwner, provider: BrowserProvider): Promise<ReadyBrowser> {
  const existing = browserOk(await getBrowserState(auth, agentId));
  if (hasContext(existing)) return existing;

  const contextId = await provider.createContext();
  const recorded = await createBrowserRow(auth, agentId, contextId);
  if (!recorded.ok) {
    await provider.deleteContext(contextId).catch(() => {});
    throw new BrowserError(userMessage(recorded));
  }
  const { created, state } = recorded.data;

  // Another run created the row first, so this context isn't needed.
  if (!created) await provider.deleteContext(contextId).catch(() => {});
  if (!hasContext(state)) throw new BrowserError("The cloud browser couldn't start. Please try again.");
  return state;
}

function describeStartError(err: unknown): BrowserError {
  const status = (err as { status?: unknown })?.status;
  console.error("Cloud browser session failed to start", { name: err instanceof Error ? err.name : typeof err, status });
  if (status === 429) return new BrowserError("All cloud browsers are in use right now. Try again in a minute.");
  if (status === 401 || status === 403) return new BrowserError("The cloud browser's API key was rejected.");
  if (status === 402) return new BrowserError("The cloud browser has run out of browser time.");
  return new BrowserError("The cloud browser couldn't start. Please try again.");
}

/**
 * Starts a session on the agent's login context, so saved logins carry over from earlier sessions and
 * anything new is saved when this one closes. Throws BrowserError if another session has the browser.
 */
export async function openSession(
  auth: ApiAuth,
  owner: BrowserOwner,
  kind: SessionKind,
  timeoutSeconds: number,
  provider: BrowserProvider = browserbaseProvider,
): Promise<BrowserLease> {
  let browser: ReadyBrowser;
  try {
    browser = await getOrCreateBrowser(auth, owner, provider);
  } catch (err) {
    throw err instanceof BrowserError ? err : describeStartError(err);
  }

  const held = browser.sessionId;
  const holder = liveHolder(browser, Date.now());
  if (holder && (holder === STARTING || (await provider.isSessionOpen(holder)))) {
    throw new BrowserBusyError(busyMessage(browser.sessionKind));
  }

  // Compare-and-set on the value read above, so of two simultaneous runs only one gets the browser.
  browserOk(await leaseBrowser(auth, owner.agentId, kind, held));

  let sessionId: string | undefined;
  let leaseLost = false;
  try {
    const wait = syncWaitMs(browser.lastSessionEndedAt, Date.now());
    if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait));

    sessionId = await provider.createSession(browser.contextId, timeoutSeconds);
    const liveViewUrl = await provider.liveViewUrl(sessionId);

    const confirmed = await confirmLease(auth, owner.agentId, { sessionId, liveViewUrl, timeoutSeconds });
    if (!confirmed.ok && confirmed.code === "lease_lost") {
      // The lease ran out while the session started and another run took the browser: its lease isn't ours to give back.
      leaseLost = true;
      throw new BrowserBusyError(BUSY_MESSAGE);
    }
    browserOk(confirmed);

    return { sessionId, liveViewUrl, signedInHosts: browser.signedInHosts };
  } catch (err) {
    // A session nobody is tracking would only end with its timeout.
    if (sessionId) await provider.releaseSession(sessionId).catch(() => {});
    if (!leaseLost) await abortLease(auth, owner.agentId);
    throw err instanceof BrowserError ? err : describeStartError(err);
  }
}

/** Ends the session, which also saves its logins to the context. Safe to call twice. */
export async function closeSession(
  auth: ApiAuth,
  agentId: string,
  sessionId: string,
  provider: BrowserProvider = browserbaseProvider,
): Promise<void> {
  try {
    await provider.releaseSession(sessionId);
  } catch (err) {
    // Usually it has already ended. If not, api_timeout still ends it.
    console.error("Cloud browser session release failed", { status: (err as { status?: unknown })?.status });
  }
  const released = await releaseLease(auth, agentId, sessionId);
  if (!released.ok) console.error("Cloud browser lease release failed", { status: released.status });
}

export async function addSignedInHost(auth: ApiAuth, agentId: string, url: string): Promise<void> {
  const host = registrableHost(url);
  if (!host) return;
  browserOk(await addHost(auth, agentId, host));
}

/** Sites with a saved login, known before any session opens, so a run can use them without asking again. */
export async function getSavedLoginHosts(auth: ApiAuth, agentId: string): Promise<string[]> {
  return browserOk(await getBrowserState(auth, agentId)).signedInHosts;
}

/** Forgets every login by deleting the context. The next session gets a new, empty one. Throws an ApiError (409 while a session holds the browser). */
export async function signOutOfAllSites(auth: ApiAuth, agentId: string, provider: BrowserProvider = browserbaseProvider): Promise<void> {
  const { contextId } = expectOk(await signOutRow(auth, agentId));
  if (!contextId) return;
  await provider.deleteContext(contextId).catch((err) => console.error("Cloud browser context delete failed", { status: err?.status }));
}
