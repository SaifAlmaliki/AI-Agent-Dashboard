import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import {
  COULD_NOT_CREATE,
  INVALID_APPEARANCE_MESSAGE,
  appearanceFromBody,
  createFailureMessage,
  setDashboardAppearance,
} from "./dashboards.ts";
import { UNREACHABLE_MESSAGE } from "./messages.ts";

function reply(body: BodyInit | null, status: number) {
  mock.method(globalThis, "fetch", async () => new Response(body, { status }));
}

beforeEach(() => {
  process.env.RCA_API_URL = "http://rca.test";
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

const DEFAULT_LOOK = { background: { kind: "theme" }, pattern: "none", compact: true } as const;

test("appearanceFromBody wants an object with an appearance key, null included", () => {
  assert.deepEqual(appearanceFromBody({ appearance: null }), { appearance: null });
  assert.deepEqual(appearanceFromBody({ appearance: DEFAULT_LOOK, extra: 1 }), { appearance: DEFAULT_LOOK });
  assert.deepEqual(appearanceFromBody({ appearance: { pattern: "zigzag" } }), { appearance: { pattern: "zigzag" } });
  for (const raw of [null, undefined, "x", 5, [], {}, { appearance: undefined }, [{ appearance: null }]]) {
    assert.equal(appearanceFromBody(raw), null, JSON.stringify(raw));
  }
});

test("rca-api's 422 for an appearance becomes today's 400 message, other failures pass through", async () => {
  reply('{"detail":"The request isn\'t valid.","code":"invalid_request"}', 422);
  const invalid = await setDashboardAppearance({ bearer: "t" }, "d1", { pattern: "zigzag" } as never);
  assert.deepEqual(invalid, { ok: false, status: 400, code: "invalid_request", detail: INVALID_APPEARANCE_MESSAGE });
  assert.equal(INVALID_APPEARANCE_MESSAGE, "Some of those settings aren't valid.");

  mock.restoreAll();
  reply('{"detail":"This dashboard no longer exists.","code":"not_found"}', 404);
  const gone = await setDashboardAppearance({ bearer: "t" }, "d1", null);
  assert.deepEqual(gone, { ok: false, status: 404, code: "not_found", detail: "This dashboard no longer exists." });

  mock.restoreAll();
  reply(null, 204);
  assert.deepEqual(await setDashboardAppearance({ bearer: "t" }, "d1", null), { ok: true, data: undefined });
});

test("a failed create shows the name message for a 400, the retry text for 503, and a fixed sentence otherwise", () => {
  const failure = (status: number, detail: string) => ({ status, detail });
  assert.equal(createFailureMessage(failure(400, "Please give your dashboard a name.")), "Please give your dashboard a name.");
  assert.equal(createFailureMessage(failure(503, "The service isn't reachable.")), UNREACHABLE_MESSAGE);
  assert.equal(COULD_NOT_CREATE, "Could not create your dashboard. Please try again.");
  for (const status of [401, 403, 404, 409, 422, 500]) {
    assert.equal(createFailureMessage(failure(status, "Something went wrong.")), COULD_NOT_CREATE, String(status));
  }
});
