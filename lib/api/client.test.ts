import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { api, ApiError, asBadRequest, expectOk, nullOnApiError, orFailure, tryApi, userMessage } from "./client.ts";

const BASE = "http://rca.test";
let calls: { url: string; init: RequestInit }[] = [];

function reply(body: BodyInit | null, status = 200) {
  mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(body, { status });
  });
}

beforeEach(() => {
  calls = [];
  process.env.RCA_API_URL = `${BASE}/`;
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

test("substitutes path params and query", async () => {
  reply("{}");
  await api({ bearer: "t" }, "get", "/v1/incidents/{id}", { params: { id: "a/b c" }, query: { show_ignored: true } });
  assert.equal(calls[0].url, `${BASE}/v1/incidents/a%2Fb%20c?show_ignored=true`);
  assert.equal(calls[0].init.method, "GET");
  assert.equal(calls[0].init.cache, "no-store");
});

test("sends the bearer and a JSON body", async () => {
  reply('{"token":"x"}');
  await api({ bearer: "secret-token" }, "post", "/v1/auth/change-password", {
    body: { current: "a", next: "b" },
  });
  const headers = new Headers(calls[0].init.headers);
  assert.equal(headers.get("authorization"), "Bearer secret-token");
  assert.equal(headers.get("content-type"), "application/json");
  assert.equal(calls[0].init.body, JSON.stringify({ current: "a", next: "b" }));
});

test("sends no authorization without auth", async () => {
  reply('{"token":"x","expiresAt":"2030-01-01T00:00:00Z","mustChangePassword":false}');
  const result = await api(null, "post", "/v1/auth/sign-in", { body: { email: "a@b.c", password: "pw" } });
  assert.equal(new Headers(calls[0].init.headers).get("authorization"), null);
  assert.equal(result.ok && result.data.token, "x");
});

test("maps {detail, code} errors", async () => {
  reply(JSON.stringify({ detail: "Email or password is incorrect.", code: "bad_credentials" }), 401);
  const result = await api(null, "post", "/v1/auth/sign-in", { body: { email: "a", password: "b" } });
  assert.deepEqual(result, { ok: false, status: 401, code: "bad_credentials", detail: "Email or password is incorrect." });
});

test("an unreadable error body is http_<status>", async () => {
  reply("<html>bad gateway</html>", 502);
  const result = await api({ bearer: "t" }, "get", "/v1/auth/session");
  assert.deepEqual(result, { ok: false, status: 502, code: "http_502", detail: "Something went wrong. Try again." });
});

test("maps network failures and timeouts to 503 unreachable", async () => {
  const unreachable = { ok: false, status: 503, code: "unreachable", detail: "The service isn't reachable." };
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  assert.deepEqual(await api({ bearer: "t" }, "get", "/v1/auth/session"), unreachable);
  mock.restoreAll();

  mock.method(globalThis, "fetch", (_url: string, init: RequestInit) =>
    new Promise((_resolve, reject) => {
      init.signal?.addEventListener("abort", () => reject(init.signal?.reason));
    }),
  );
  assert.deepEqual(await api({ bearer: "t" }, "get", "/v1/auth/session", { timeoutMs: 20 }), unreachable);
});

test("missing RCA_API_URL is 503 unreachable", async () => {
  delete process.env.RCA_API_URL;
  reply("{}");
  const result = await api({ bearer: "t" }, "get", "/v1/auth/session");
  assert.deepEqual(result, { ok: false, status: 503, code: "unreachable", detail: "The service isn't reachable." });
  assert.equal(calls.length, 0);
});

test("204 gives undefined data", async () => {
  reply(null, 204);
  const result = await api({ bearer: "t" }, "post", "/v1/auth/sign-out");
  assert.deepEqual(result, { ok: true, data: undefined });
});

test("expectOk returns the data or throws an ApiError", () => {
  assert.equal(expectOk({ ok: true, data: 5 }), 5);
  assert.throws(
    () => expectOk({ ok: false, status: 401, code: "unauthorized", detail: "Please sign in again." }),
    (error: unknown) => error instanceof ApiError && error.status === 401 && error.code === "unauthorized",
  );
});

test("userMessage says retry for an unreachable service and otherwise passes rca-api's text on", () => {
  const unreachable = { status: 503, detail: "The service isn't reachable." };
  assert.equal(userMessage(unreachable), "The service isn't reachable. Try again.");
  assert.equal(
    userMessage({ status: 423, detail: "Too many attempts. Try again in a few minutes." }),
    "Too many attempts. Try again in a few minutes.",
  );
});

test("orFailure returns the value, a Response for an ApiError, and rethrows anything else", async () => {
  assert.equal(await orFailure(async () => 5), 5);
  assert.equal(await orFailure(async () => null), null);

  const failure = await orFailure(async () => {
    throw new ApiError({ ok: false, status: 503, code: "unreachable", detail: "The service isn't reachable." });
  });
  assert.ok(failure instanceof Response);
  assert.equal(failure.status, 503);

  await assert.rejects(
    orFailure(async () => {
      throw new Error("boom");
    }),
    /boom/,
  );
});

const unreachableError = () =>
  new ApiError({ ok: false, status: 503, code: "unreachable", detail: "The service isn't reachable." });

test("tryApi gives the value, or a readable message and status for an ApiError, and rethrows anything else", async () => {
  assert.deepEqual(await tryApi(async () => 5), { ok: true, value: 5 });
  assert.deepEqual(
    await tryApi(async () => {
      throw unreachableError();
    }),
    { ok: false, message: "The service isn't reachable. Try again.", status: 503 },
  );
  assert.deepEqual(
    await tryApi(async () => {
      throw new ApiError({ ok: false, status: 500, code: "internal", detail: "Something went wrong." });
    }),
    { ok: false, message: "Something went wrong.", status: 500 },
  );
  await assert.rejects(
    tryApi(async () => {
      throw new Error("boom");
    }),
    /boom/,
  );
});

test("nullOnApiError reads an unreachable service as nothing, and rethrows anything else", async () => {
  assert.deepEqual(await nullOnApiError(async () => ({ user: 1 })), { user: 1 });
  assert.equal(
    await nullOnApiError(async () => {
      throw unreachableError();
    }),
    null,
  );
  const serverError = new ApiError({ ok: false, status: 500, code: "internal", detail: "Something went wrong." });
  await assert.rejects(
    nullOnApiError(async () => {
      throw serverError;
    }),
    (error: unknown) => error === serverError,
  );
  await assert.rejects(
    nullOnApiError(async () => {
      throw new Error("boom");
    }),
    /boom/,
  );
});

test("asBadRequest turns rca-api's 422 into a 400 with the given message and leaves everything else alone", () => {
  const message = "Some of those settings aren't valid.";
  const refused = { ok: false, status: 422, code: "invalid_request", detail: "The request isn't valid." } as const;
  assert.deepEqual(asBadRequest(refused, message), { ok: false, status: 400, code: "invalid_request", detail: message });
  const gone = { ok: false, status: 404, code: "not_found", detail: "Gone." } as const;
  assert.equal(asBadRequest(gone, message), gone);
  const fine = { ok: true, data: 1 } as const;
  assert.equal(asBadRequest(fine, message), fine);
});
