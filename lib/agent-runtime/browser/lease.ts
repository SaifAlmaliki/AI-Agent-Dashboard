import Browserbase from "@browserbasehq/sdk";
import { registrableHost } from "@/lib/agent-runtime/browser/hosts";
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
} from "@/lib/api/browsers";
import { expectOk, userMessage, type ApiResult, type ApiAuth } from "@/lib/api/client";

/** A browser problem. The message is safe to show to the model and the user. */
export class BrowserError extends Error {}
/** Another run has the agent's browser, so trying again later can work. */
export class BrowserBusyError extends BrowserError {}

export type BrowserOwner = { agentId: string; userId: string };
export type BrowserLease = { sessionId: string; liveViewUrl: string; signedInHosts: string[] };

/** Placeholder in `session_id` while a session is being created. */
const STARTING = "starting";
/** Browserbase saves a context when its session closes, and that takes a few seconds. */
const CONTEXT_SYNC_MS = 5_000;

export const isBrowserAvailable = () => !!process.env.BROWSERBASE_API_KEY;

let client: Browserbase | undefined;
export function getBrowserbase(): Browserbase {
  const apiKey = process.env.BROWSERBASE_API_KEY;
  if (!apiKey) throw new BrowserError("The cloud browser isn't set up on this server.");
  client ??= new Browserbase({ apiKey });
  return client;
}

/** The result's value, or a BrowserError saying what rca-api said (a retry hint when it can't be reached). */
function browserOk<T>(result: ApiResult<T>): T {
  if (!result.ok) throw new BrowserError(userMessage(result));
  return result.data;
}

type ReadyBrowser = BrowserState & { contextId: string };
const hasContext = (state: BrowserState): state is ReadyBrowser => !!state.contextId;

/** Returns the agent's browser state, creating its login context the first time. */
async function getOrCreateBrowser(auth: ApiAuth, { agentId }: BrowserOwner): Promise<ReadyBrowser> {
  const existing = browserOk(await getBrowserState(auth, agentId));
  if (hasContext(existing)) return existing;

  const bb = getBrowserbase();
  const context = await bb.contexts.create({});
  const recorded = await createBrowserRow(auth, agentId, context.id);
  if (!recorded.ok) {
    await bb.contexts.delete(context.id).catch(() => {});
    throw new BrowserError(userMessage(recorded));
  }
  const { created, state } = recorded.data;

  // Another run created the row first, so this context isn't needed.
  if (!created) await bb.contexts.delete(context.id).catch(() => {});
  if (!hasContext(state)) throw new BrowserError("The cloud browser couldn't start. Please try again.");
  return state;
}

/** A lease can outlive a crashed server, so ask Browserbase whether the session is really still open. */
async function isSessionOpen(sessionId: string): Promise<boolean> {
  try {
    const session = await getBrowserbase().sessions.retrieve(sessionId);
    return session.status === "RUNNING";
  } catch {
    return false;
  }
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
): Promise<BrowserLease> {
  let browser: ReadyBrowser;
  try {
    browser = await getOrCreateBrowser(auth, owner);
  } catch (err) {
    throw err instanceof BrowserError ? err : describeStartError(err);
  }

  const held = browser.sessionId;
  const leaseLive = !!browser.leaseExpiresAt && Date.parse(browser.leaseExpiresAt) > Date.now();
  if (held && leaseLive && (held === STARTING || (await isSessionOpen(held)))) {
    throw new BrowserBusyError(
      browser.sessionKind === "login"
        ? "The owner is signing in to a site in this agent's browser. Try again when they finish."
        : "This agent's browser is being used by another task. Try again when it finishes.",
    );
  }

  // Compare-and-set on the value read above, so of two simultaneous runs only one gets the browser.
  browserOk(await leaseBrowser(auth, owner.agentId, kind, held));

  try {
    const sinceLastSession = browser.lastSessionEndedAt ? Date.now() - Date.parse(browser.lastSessionEndedAt) : Infinity;
    if (sinceLastSession < CONTEXT_SYNC_MS) {
      await new Promise((resolve) => setTimeout(resolve, CONTEXT_SYNC_MS - sinceLastSession));
    }

    const bb = getBrowserbase();
    const session = await bb.sessions.create({
      api_timeout: timeoutSeconds,
      browserSettings: { context: { id: browser.contextId, persist: true } },
    });
    const { debuggerFullscreenUrl: liveViewUrl } = await bb.sessions.debug(session.id);

    browserOk(await confirmLease(auth, owner.agentId, { sessionId: session.id, liveViewUrl, timeoutSeconds }));

    return { sessionId: session.id, liveViewUrl, signedInHosts: browser.signedInHosts };
  } catch (err) {
    await abortLease(auth, owner.agentId);
    throw describeStartError(err);
  }
}

/** Ends the session, which also saves its logins to the context. Safe to call twice. */
export async function closeSession(auth: ApiAuth, agentId: string, sessionId: string): Promise<void> {
  try {
    await getBrowserbase().sessions.update(sessionId, { status: "REQUEST_RELEASE" });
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
export async function signOutOfAllSites(auth: ApiAuth, agentId: string): Promise<void> {
  const { contextId } = expectOk(await signOutRow(auth, agentId));
  if (!contextId) return;
  await getBrowserbase()
    .contexts.delete(contextId)
    .catch((err) => console.error("Cloud browser context delete failed", { status: err?.status }));
}
