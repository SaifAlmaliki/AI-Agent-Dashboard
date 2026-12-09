import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { BrowserBusyError, BrowserError, closeSession, openSession, type BrowserProvider } from "./lease.ts";

const AUTH = { bearer: "t" };
const AGENT = "3f2b8c1e-0000-4000-8000-000000000002";
const OWNER = { agentId: AGENT, userId: "u1" };
const BASE = `/v1/agents/${AGENT}/browser`;
const BUSY = "This agent's browser is being used by another task. Try again when it finishes.";
const UNREACHABLE = "The service isn't reachable. Try again.";

type Reply = { status: number; body?: unknown };
const FUTURE = () => new Date(Date.now() + 60_000).toISOString();
const PAST = () => new Date(Date.now() - 60_000).toISOString();
const state = (over: Record<string, unknown> = {}) => ({
  contextId: "ctx-1",
  signedInHosts: ["example.com"],
  sessionId: null,
  sessionKind: null,
  liveViewUrl: null,
  currentUrl: null,
  leaseExpiresAt: null,
  lastSessionEndedAt: null,
  open: false,
  ...over,
});
const busy: Reply = { status: 409, body: { detail: BUSY, code: "browser_busy" } };
const lost: Reply = { status: 409, body: { detail: BUSY, code: "lease_lost" } };
const down: Reply = { status: 503 };
const noContent: Reply = { status: 204 };

let replies: Record<string, Reply>;
let requests: { call: string; body: any }[];
let events: string[];

/** rca-api answers by "METHOD path"; anything not listed is a 204. Every request is recorded. */
beforeEach(() => {
  replies = { [`GET ${BASE}`]: { status: 200, body: state() } };
  requests = [];
  events = [];
  process.env.RCA_API_URL = "http://rca.test";
  mock.method(console, "error", () => {});
  mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    const call = `${init.method} ${new URL(url).pathname}`;
    requests.push({ call, body: init.body ? JSON.parse(init.body as string) : undefined });
    const reply = replies[call] ?? noContent;
    if (reply === down) throw new TypeError("fetch failed");
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), { status: reply.status });
  });
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

const calls = () => requests.map((r) => r.call.replace(BASE, ""));

/** A fake Browserbase that notes what was done to it. */
function provider(over: Partial<BrowserProvider> = {}): BrowserProvider {
  return {
    createContext: async () => (events.push("createContext"), "ctx-mine"),
    deleteContext: async (id) => void events.push(`deleteContext ${id}`),
    isSessionOpen: async (id) => (events.push(`isSessionOpen ${id}`), true),
    createSession: async (contextId, seconds) => (events.push(`createSession ${contextId} ${seconds}`), "bb-new"),
    liveViewUrl: async (id) => (events.push(`liveViewUrl ${id}`), "https://live.example/bb-new"),
    releaseSession: async (id) => void events.push(`releaseSession ${id}`),
    ...over,
  };
}

test("a free browser is leased, started, confirmed and handed over with its saved logins", async () => {
  const lease = await openSession(AUTH, OWNER, "agent", 600, provider());
  assert.deepEqual(lease, { sessionId: "bb-new", liveViewUrl: "https://live.example/bb-new", signedInHosts: ["example.com"] });
  assert.deepEqual(calls(), ["GET ", "POST /lease", "PUT /lease"]);
  assert.deepEqual(requests[1].body, { kind: "agent", held: null });
  assert.deepEqual(requests[2].body, { sessionId: "bb-new", liveViewUrl: "https://live.example/bb-new", timeoutSeconds: 600 });
  assert.deepEqual(events, ["createSession ctx-1 600", "liveViewUrl bb-new"]);
});

test("the first use creates the login context and records it", async () => {
  replies[`GET ${BASE}`] = { status: 200, body: state({ contextId: null, signedInHosts: [] }) };
  replies[`POST ${BASE}`] = { status: 200, body: { created: true, state: state({ contextId: "ctx-mine", signedInHosts: [] }) } };
  await openSession(AUTH, OWNER, "agent", 60, provider());
  assert.deepEqual(requests[1].body, { contextId: "ctx-mine" });
  assert.deepEqual(events, ["createContext", "createSession ctx-mine 60", "liveViewUrl bb-new"]);
});

test("the loser of a simultaneous first use deletes its context and uses the winner's", async () => {
  replies[`GET ${BASE}`] = { status: 200, body: state({ contextId: null, signedInHosts: [] }) };
  replies[`POST ${BASE}`] = { status: 200, body: { created: false, state: state({ contextId: "ctx-winner" }) } };
  await openSession(AUTH, OWNER, "agent", 60, provider());
  assert.deepEqual(events, ["createContext", "deleteContext ctx-mine", "createSession ctx-winner 60", "liveViewUrl bb-new"]);
});

test("a context rca-api couldn't record is deleted again, and the failure keeps rca-api's message", async () => {
  replies[`GET ${BASE}`] = { status: 200, body: state({ contextId: null, signedInHosts: [] }) };
  replies[`POST ${BASE}`] = down;
  await assert.rejects(openSession(AUTH, OWNER, "agent", 60, provider()), (err) => err instanceof BrowserError && err.message === UNREACHABLE);
  assert.deepEqual(events, ["createContext", "deleteContext ctx-mine"]);
});

test("a live lease on an open session is busy, with the message for whoever holds it", async () => {
  for (const [kind, message] of [
    ["agent", BUSY],
    ["login", "The owner is signing in to a site in this agent's browser. Try again when they finish."],
  ] as const) {
    events = [];
    replies[`GET ${BASE}`] = { status: 200, body: state({ sessionId: "bb-1", sessionKind: kind, leaseExpiresAt: FUTURE(), open: true }) };
    await assert.rejects(openSession(AUTH, OWNER, "agent", 60, provider()), (err) => err instanceof BrowserBusyError && err.message === message);
    assert.deepEqual(events, ["isSessionOpen bb-1"]);
  }
  assert.ok(!calls().includes("POST /lease"));
});

test("a session that is still starting is busy without asking Browserbase", async () => {
  replies[`GET ${BASE}`] = { status: 200, body: state({ sessionId: "starting", sessionKind: "agent", leaseExpiresAt: FUTURE() }) };
  await assert.rejects(openSession(AUTH, OWNER, "agent", 60, provider()), BrowserBusyError);
  assert.deepEqual(events, []);
});

test("a lease whose session Browserbase no longer runs, or that expired, is taken over with that session as `held`", async () => {
  replies[`GET ${BASE}`] = { status: 200, body: state({ sessionId: "bb-1", sessionKind: "agent", leaseExpiresAt: FUTURE(), open: true }) };
  await openSession(AUTH, OWNER, "login", 60, provider({ isSessionOpen: async () => false }));
  assert.deepEqual(requests.find((r) => r.call.endsWith("POST " + BASE + "/lease"))?.body, { kind: "login", held: "bb-1" });

  requests = [];
  replies[`GET ${BASE}`] = { status: 200, body: state({ sessionId: "bb-2", sessionKind: "agent", leaseExpiresAt: PAST() }) };
  await openSession(AUTH, OWNER, "agent", 60, provider());
  assert.deepEqual(requests[1].body, { kind: "agent", held: "bb-2" });
});

test("losing the compare-and-set is a plain BrowserError, not a busy wait, and starts nothing", async () => {
  replies[`POST ${BASE}/lease`] = busy;
  await assert.rejects(openSession(AUTH, OWNER, "agent", 60, provider()), (err) => err instanceof BrowserError && !(err instanceof BrowserBusyError) && err.message === BUSY);
  assert.deepEqual(events, []);
  assert.deepEqual(calls(), ["GET ", "POST /lease"]);
});

test("a session that can't be confirmed is released at Browserbase and the lease given back, keeping rca-api's message", async () => {
  replies[`PUT ${BASE}/lease`] = down;
  await assert.rejects(openSession(AUTH, OWNER, "agent", 60, provider()), (err) => err instanceof BrowserError && err.message === UNREACHABLE);
  assert.deepEqual(events.slice(-1), ["releaseSession bb-new"]);
  assert.deepEqual(calls().slice(-1), ["POST /lease/abort"]);
});

test("a failure to get the live view releases the session too", async () => {
  await assert.rejects(
    openSession(AUTH, OWNER, "agent", 60, provider({ liveViewUrl: async () => { throw Object.assign(new Error("boom"), { status: 500 }); } })),
    (err) => err instanceof BrowserError && err.message === "The cloud browser couldn't start. Please try again.",
  );
  assert.deepEqual(events.slice(-1), ["releaseSession bb-new"]);
  assert.deepEqual(calls().slice(-1), ["POST /lease/abort"]);
});

test("a lease lost while the session started: the session is released, the other run's lease is left alone, and it reads as busy", async () => {
  replies[`PUT ${BASE}/lease`] = lost;
  await assert.rejects(openSession(AUTH, OWNER, "agent", 60, provider()), (err) => err instanceof BrowserBusyError && err.message === BUSY);
  assert.deepEqual(events.slice(-1), ["releaseSession bb-new"]);
  assert.ok(!calls().includes("POST /lease/abort"));
});

test("Browserbase refusing to start a session gives its own message and the lease back, with nothing to release", async () => {
  const refused = provider({ createSession: async () => { throw Object.assign(new Error("full"), { status: 429 }); } });
  await assert.rejects(openSession(AUTH, OWNER, "agent", 60, refused), (err) => err instanceof BrowserError && err.message === "All cloud browsers are in use right now. Try again in a minute.");
  assert.deepEqual(events, []);
  assert.deepEqual(calls().slice(-1), ["POST /lease/abort"]);
});

test("closing releases the session at Browserbase and the lease, even when Browserbase refuses", async () => {
  await closeSession(AUTH, AGENT, "bb-1", provider({ releaseSession: async () => { throw new Error("already ended"); } }));
  assert.deepEqual(requests, [{ call: `POST ${BASE}/lease/release`, body: { sessionId: "bb-1" } }]);

  requests = [];
  replies[`POST ${BASE}/lease/release`] = down;
  await closeSession(AUTH, AGENT, "bb-1", provider());
  assert.deepEqual(events, ["releaseSession bb-1"]);
});
