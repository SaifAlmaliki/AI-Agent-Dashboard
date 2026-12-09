// Server-only: the cloud-browser endpoints of rca-api (the lease on an agent's browser). Import from route handlers and the agent runtime.
import { api, type ApiAuth } from "./client.ts";
import type { components } from "./types.ts";

export type BrowserState = components["schemas"]["BrowserStateOut"];
export type SessionKind = NonNullable<BrowserState["sessionKind"]>;

const path = (agentId: string) => ({ id: agentId });

/** One cheap read: the login dialog repeats it every two seconds. */
export const getBrowserState = (auth: ApiAuth, agentId: string) => api(auth, "get", "/v1/agents/{id}/browser", { params: path(agentId) });

/** Records the agent's login context. `created` is false when another run recorded its own first. */
export const createBrowserRow = (auth: ApiAuth, agentId: string, contextId: string) =>
  api(auth, "post", "/v1/agents/{id}/browser", { params: path(agentId), body: { contextId } });

/** Takes the browser for a new session if its session is still `held` (null: none). 409 `browser_busy` when it moved. */
export const leaseBrowser = (auth: ApiAuth, agentId: string, kind: SessionKind, held: string | null) =>
  api(auth, "post", "/v1/agents/{id}/browser/lease", { params: path(agentId), body: { kind, held } });

/** The session was created: it takes the place of the starting lease. */
export const confirmLease = (auth: ApiAuth, agentId: string, session: { sessionId: string; liveViewUrl: string; timeoutSeconds: number }) =>
  api(auth, "put", "/v1/agents/{id}/browser/lease", { params: path(agentId), body: session });

/** The session failed to start: gives the browser back. */
export const abortLease = (auth: ApiAuth, agentId: string) => api(auth, "post", "/v1/agents/{id}/browser/lease/abort", { params: path(agentId) });

/** The session ended: gives the browser back. */
export const releaseLease = (auth: ApiAuth, agentId: string, sessionId: string) =>
  api(auth, "post", "/v1/agents/{id}/browser/lease/release", { params: path(agentId), body: { sessionId } });

/** Shown in the panel. Fire and forget: it never waits, never throws, and a failure doesn't matter to the run. */
export function saveCurrentUrl(auth: ApiAuth, agentId: string, sessionId: string, url: string): void {
  void api(auth, "post", "/v1/agents/{id}/browser/current-url", { params: path(agentId), body: { sessionId, url } });
}

/** Adds a site the browser has a login for; one already listed stays listed once. */
export const addSignedInHost = (auth: ApiAuth, agentId: string, host: string) =>
  api(auth, "post", "/v1/agents/{id}/browser/hosts", { params: path(agentId), body: { host } });

/** Removes the browser row unless a session holds it (409 `browser_in_use`) and returns the context to delete at Browserbase. */
export const signOutRow = (auth: ApiAuth, agentId: string) => api(auth, "delete", "/v1/agents/{id}/browser", { params: path(agentId) });
