import Browserbase from "@browserbasehq/sdk";
import { and, eq, isNull, lt, or, sql } from "drizzle-orm";
import { agentBrowsers, db } from "@/db";
import { registrableHost } from "@/lib/agent-runtime/browser/hosts";

/** A browser problem. The message is safe to show to the model and the user. */
export class BrowserError extends Error {}
/** Another run has the agent's browser, so trying again later can work. */
export class BrowserBusyError extends BrowserError {}

export type SessionKind = "agent" | "login";
export type BrowserOwner = { agentId: string; userId: string };
export type BrowserLease = { sessionId: string; liveViewUrl: string; signedInHosts: string[] };

/** Placeholder in `session_id` while a session is being created. */
const STARTING = "starting";
const STARTING_LEASE_MS = 60_000;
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

/** Returns the agent's browser row, creating its login context the first time. */
async function getOrCreateBrowser({ agentId, userId }: BrowserOwner) {
  const existing = await db.query.agentBrowsers.findFirst({ where: eq(agentBrowsers.agentId, agentId) });
  if (existing) return existing;

  const bb = getBrowserbase();
  const context = await bb.contexts.create({});
  const [created] = await db
    .insert(agentBrowsers)
    .values({ agentId, userId, contextId: context.id })
    .onConflictDoNothing()
    .returning();
  if (created) return created;

  // Another run created the row first, so this context isn't needed.
  await bb.contexts.delete(context.id).catch(() => {});
  const winner = await db.query.agentBrowsers.findFirst({ where: eq(agentBrowsers.agentId, agentId) });
  if (!winner) throw new BrowserError("The cloud browser couldn't start. Please try again.");
  return winner;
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
  if (status === 402) return new BrowserError("The cloud browser plan has run out of browser time.");
  return new BrowserError("The cloud browser couldn't start. Please try again.");
}

/**
 * Starts a session on the agent's login context, so saved logins carry over from earlier sessions and
 * anything new is saved when this one closes. Throws BrowserError if another session has the browser.
 */
export async function openSession(
  owner: BrowserOwner,
  kind: SessionKind,
  timeoutSeconds: number,
): Promise<BrowserLease> {
  let browser;
  try {
    browser = await getOrCreateBrowser(owner);
  } catch (err) {
    throw err instanceof BrowserError ? err : describeStartError(err);
  }

  const held = browser.sessionId;
  const leaseLive = !!browser.leaseExpiresAt && browser.leaseExpiresAt.getTime() > Date.now();
  if (held && leaseLive && (held === STARTING || (await isSessionOpen(held)))) {
    throw new BrowserBusyError(
      browser.sessionKind === "login"
        ? "The owner is signing in to a site in this agent's browser. Try again when they finish."
        : "This agent's browser is being used by another task. Try again when it finishes.",
    );
  }

  // Compare-and-set on the value read above, so of two simultaneous runs only one gets the browser.
  const [claimed] = await db
    .update(agentBrowsers)
    .set({
      sessionId: STARTING,
      sessionKind: kind,
      liveViewUrl: null,
      currentUrl: null,
      leaseExpiresAt: new Date(Date.now() + STARTING_LEASE_MS),
    })
    .where(
      and(
        eq(agentBrowsers.agentId, owner.agentId),
        held ? eq(agentBrowsers.sessionId, held) : isNull(agentBrowsers.sessionId),
      ),
    )
    .returning({ agentId: agentBrowsers.agentId });
  if (!claimed) throw new BrowserError("This agent's browser is being used by another task. Try again when it finishes.");

  try {
    const sinceLastSession = browser.lastSessionEndedAt ? Date.now() - browser.lastSessionEndedAt.getTime() : Infinity;
    if (sinceLastSession < CONTEXT_SYNC_MS) {
      await new Promise((resolve) => setTimeout(resolve, CONTEXT_SYNC_MS - sinceLastSession));
    }

    const bb = getBrowserbase();
    const session = await bb.sessions.create({
      api_timeout: timeoutSeconds,
      browserSettings: { context: { id: browser.contextId, persist: true } },
    });
    const { debuggerFullscreenUrl: liveViewUrl } = await bb.sessions.debug(session.id);

    await db
      .update(agentBrowsers)
      .set({
        sessionId: session.id,
        liveViewUrl,
        leaseExpiresAt: new Date(Date.now() + timeoutSeconds * 1000),
      })
      .where(eq(agentBrowsers.agentId, owner.agentId));

    return { sessionId: session.id, liveViewUrl, signedInHosts: browser.signedInHosts };
  } catch (err) {
    await db
      .update(agentBrowsers)
      .set({ sessionId: null, sessionKind: null, leaseExpiresAt: null })
      .where(and(eq(agentBrowsers.agentId, owner.agentId), eq(agentBrowsers.sessionId, STARTING)));
    throw describeStartError(err);
  }
}

/** Ends the session, which also saves its logins to the context. Safe to call twice. */
export async function closeSession(agentId: string, sessionId: string): Promise<void> {
  try {
    await getBrowserbase().sessions.update(sessionId, { status: "REQUEST_RELEASE" });
  } catch (err) {
    // Usually it has already ended. If not, api_timeout still ends it.
    console.error("Cloud browser session release failed", { status: (err as { status?: unknown })?.status });
  }
  await db
    .update(agentBrowsers)
    .set({
      sessionId: null,
      sessionKind: null,
      liveViewUrl: null,
      currentUrl: null,
      leaseExpiresAt: null,
      lastSessionEndedAt: new Date(),
    })
    .where(and(eq(agentBrowsers.agentId, agentId), eq(agentBrowsers.sessionId, sessionId)));
}

/** Shown in the panel. Failing to save it doesn't matter to the run. */
export function saveCurrentUrl(agentId: string, sessionId: string, url: string): void {
  db.update(agentBrowsers)
    .set({ currentUrl: url })
    .where(and(eq(agentBrowsers.agentId, agentId), eq(agentBrowsers.sessionId, sessionId)))
    .catch(() => {});
}

export async function addSignedInHost(agentId: string, url: string): Promise<void> {
  const host = registrableHost(url);
  if (!host) return;
  await db
    .update(agentBrowsers)
    .set({ signedInHosts: sql`array_append(${agentBrowsers.signedInHosts}, ${host})` })
    .where(and(eq(agentBrowsers.agentId, agentId), sql`NOT (${host} = ANY(${agentBrowsers.signedInHosts}))`));
}

/** Sites with a saved login, known before any session opens, so a run can use them without asking again. */
export async function getSavedLoginHosts(agentId: string): Promise<string[]> {
  const row = await db.query.agentBrowsers.findFirst({
    where: eq(agentBrowsers.agentId, agentId),
    columns: { signedInHosts: true },
  });
  return row?.signedInHosts ?? [];
}

/** The session that's open right now, if any. An expired lease counts as closed. */
export async function getBrowserState(agentId: string) {
  const row = await db.query.agentBrowsers.findFirst({ where: eq(agentBrowsers.agentId, agentId) });
  const open = !!row?.sessionId && row.sessionId !== STARTING && !!row.leaseExpiresAt && row.leaseExpiresAt.getTime() > Date.now();
  return { row, open };
}

/** Forgets every login by deleting the context. The next session gets a new, empty one. */
export async function signOutOfAllSites(agentId: string): Promise<void> {
  const [removed] = await db
    .delete(agentBrowsers)
    .where(
      and(
        eq(agentBrowsers.agentId, agentId),
        or(isNull(agentBrowsers.sessionId), lt(agentBrowsers.leaseExpiresAt, new Date())),
      ),
    )
    .returning({ contextId: agentBrowsers.contextId });
  if (!removed) {
    const { row } = await getBrowserState(agentId);
    if (row) throw new BrowserError("The browser is in use. Try again when it finishes.");
    return;
  }
  await getBrowserbase()
    .contexts.delete(removed.contextId)
    .catch((err) => console.error("Cloud browser context delete failed", { status: err?.status }));
}
