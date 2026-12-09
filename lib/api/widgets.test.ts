import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import {
  CANT_COPY,
  INVALID_LAYOUT,
  INVALID_SETTINGS,
  changesFromBody,
  deleteWidget,
  duplicateWidget,
  getWidget,
  itemsFromBody,
  layoutFromBody,
  listWidgets,
  saveLayout,
  updateWidget,
} from "./widgets.ts";

const AUTH = { bearer: "t" };
const BOX = { x: 0, y: 0, w: 4, h: 2 };
let calls: { url: string; init: RequestInit }[] = [];

function reply(body: BodyInit | null, status: number) {
  mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(body, { status });
  });
}
const refusal = (status: number, detail: string, code: string) => reply(JSON.stringify({ detail, code }), status);

beforeEach(() => {
  calls = [];
  process.env.RCA_API_URL = "http://rca.test";
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

test("the list is asked for with camelCase query parameters, and only the ones given", async () => {
  reply("[]", 200);
  assert.deepEqual(await listWidgets(AUTH, { agentId: "a1" }), []);
  await listWidgets(AUTH, { dashboardId: "d1" });
  await listWidgets(AUTH, { agentId: "a1", dashboardId: "d1" });
  assert.deepEqual(
    calls.map((call) => call.url),
    ["http://rca.test/v1/widgets?agentId=a1", "http://rca.test/v1/widgets?dashboardId=d1", "http://rca.test/v1/widgets?agentId=a1&dashboardId=d1"],
  );
});

test("a failed list throws an ApiError, so a page can show the unreachable text", async () => {
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(listWidgets(AUTH, { agentId: "a1" }), (error: unknown) => error instanceof ApiError && error.status === 503);
});

test("getWidget gives undefined for a widget that isn't there and throws for anything else", async () => {
  refusal(404, "This widget no longer exists.", "not_found");
  assert.equal(await getWidget(AUTH, "w1"), undefined);
  mock.restoreAll();
  refusal(500, "Something went wrong.", "internal");
  await assert.rejects(getWidget(AUTH, "w1"), (error: unknown) => error instanceof ApiError && error.status === 500);
});

test("rca-api's 422 for settings or a box becomes today's 400 message; other failures pass through", async () => {
  refusal(422, "The request isn't valid.", "invalid_request");
  const settings = await updateWidget(AUTH, "w1", { size: "huge" } as never);
  assert.deepEqual(settings, { ok: false, status: 400, code: "invalid_request", detail: INVALID_SETTINGS });
  assert.deepEqual(await duplicateWidget(AUTH, "w1", BOX), { ok: false, status: 400, code: "invalid_request", detail: CANT_COPY });
  assert.deepEqual(await saveLayout(AUTH, "d1", []), { ok: false, status: 400, code: "invalid_request", detail: INVALID_LAYOUT });
  assert.equal(INVALID_SETTINGS, "Some of those settings aren't valid.");
  assert.equal(CANT_COPY, "That widget can't be copied.");
  assert.equal(INVALID_LAYOUT, "That layout isn't valid.");

  mock.restoreAll();
  refusal(409, "This agent already has as many widgets as it can keep. Delete one first.", "limit_reached");
  assert.deepEqual(await duplicateWidget(AUTH, "w1", null), {
    ok: false,
    status: 409,
    code: "limit_reached",
    detail: "This agent already has as many widgets as it can keep. Delete one first.",
  });
});

test("the calls go to the widget routes with the body rca-api wants", async () => {
  reply(null, 204);
  await deleteWidget(AUTH, "w 1");
  await saveLayout(AUTH, "d1", [{ id: "w1", box: BOX }]);
  assert.deepEqual(
    calls.map((call) => [call.init.method, call.url, call.init.body]),
    [
      ["DELETE", "http://rca.test/v1/widgets/w%201", undefined],
      ["PUT", "http://rca.test/v1/dashboards/d1/layout", JSON.stringify({ items: [{ id: "w1", box: BOX }] })],
    ],
  );
  mock.restoreAll();
  reply("{}", 201);
  await duplicateWidget(AUTH, "w1", null);
  assert.equal(calls[2].init.body, JSON.stringify({ layout: null }));
});

test("the body helpers only check the shape and leave the values to rca-api", () => {
  assert.deepEqual(changesFromBody({ appearance: null }), { appearance: null });
  assert.deepEqual(changesFromBody({}), {});
  for (const raw of [null, undefined, "x", 5, []]) assert.equal(changesFromBody(raw), null, JSON.stringify(raw));

  assert.deepEqual(layoutFromBody({ layout: BOX }), BOX);
  assert.equal(layoutFromBody({ layout: null }), null);
  assert.equal(layoutFromBody({}), null);
  for (const raw of [null, undefined, "x", []]) assert.equal(layoutFromBody(raw), null, JSON.stringify(raw));

  assert.deepEqual(itemsFromBody({ items: [{ id: "w1", box: BOX }] }), [{ id: "w1", box: BOX }]);
  assert.deepEqual(itemsFromBody({ items: [] }), []);
  for (const raw of [null, undefined, {}, { items: "x" }, { items: null }, [{ id: "w1" }]]) assert.equal(itemsFromBody(raw), null, JSON.stringify(raw));
});
