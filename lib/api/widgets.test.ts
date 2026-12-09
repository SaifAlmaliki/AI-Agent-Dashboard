import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import {
  CANT_COPY,
  DESIGN_UNAVAILABLE,
  INVALID_LAYOUT,
  INVALID_SCHEDULE,
  INVALID_SETTINGS,
  changeWidgetSchedule,
  changesFromBody,
  deleteWidget,
  duplicateWidget,
  getWidget,
  itemsFromBody,
  layoutFromBody,
  listWidgets,
  proposeWidget,
  refreshWidget,
  saveLayout,
  scheduleChangeFromBody,
  selectWidgetDesign,
  updateWidget,
  writeWidgetData,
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

const DATA = { headline: null, stats: [], series: null, items: [], parts: [], progress: null, note: null };
const DESIGN = { name: "A", form: "trend", theme: "ocean", icon: "bar-chart", logo: null, pattern: "none" } as never;
const WIDGET = { id: "w1", agentId: "a1", title: "Sales", schedule: { kind: "daily", times: ["08:00"] }, timezone: "UTC", scheduleEnabled: true };

test("a proposal is posted to the agent with camelCase fields, and rca-api's refusals come back as they are", async () => {
  reply('{"id":"p1"}', 201);
  const proposal = { title: "Sales", subtitle: null, data: DATA, designs: [DESIGN], schedule: null, refreshBrief: "Read it.", timezone: "UTC", isPrivate: false, edit: { widgetId: "w1", fields: ["title" as const] } };
  assert.deepEqual(await proposeWidget(AUTH, "a 1", proposal as never), { ok: true, data: { id: "p1" } });
  assert.deepEqual([calls[0].init.method, calls[0].url], ["POST", "http://rca.test/v1/agents/a%201/widget-proposals"]);
  assert.deepEqual(JSON.parse(calls[0].init.body as string), proposal);

  mock.restoreAll();
  refusal(409, "This agent has the most widgets it can have.", "limit_reached");
  const full = await proposeWidget(AUTH, "a1", proposal as never);
  assert.deepEqual(full, { ok: false, status: 409, code: "limit_reached", detail: "This agent has the most widgets it can have." });
});

test("a pick sends the resolved design and the dashboard, and answers with the widget as the browser knows it", async () => {
  reply(JSON.stringify({ kind: "added", widget: WIDGET }), 200);
  const picked = await selectWidgetDesign(AUTH, "p1", { design: 1, resolvedDesign: DESIGN, dashboardId: "d1" });
  assert.deepEqual(picked, { ok: true, data: { kind: "added", widget: WIDGET } });
  assert.equal(calls[0].url, "http://rca.test/v1/widgets/p1/select");
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { design: 1, resolvedDesign: DESIGN, dashboardId: "d1" });

  mock.restoreAll();
  refusal(409, "You've already picked a design for this widget.", "already_picked");
  assert.deepEqual(await selectWidgetDesign(AUTH, "p1", { design: 0, resolvedDesign: DESIGN }), { ok: false, status: 409, code: "already_picked", detail: "You've already picked a design for this widget." });
  mock.restoreAll();
  refusal(422, "The request isn't valid.", "invalid_request");
  assert.deepEqual(await selectWidgetDesign(AUTH, "p1", { design: 9, resolvedDesign: DESIGN }), { ok: false, status: 400, code: "invalid_request", detail: DESIGN_UNAVAILABLE });
});

test("writing data posts the flags with it; a widget that is gone is false, any other refusal throws", async () => {
  reply(null, 204);
  assert.equal(await writeWidgetData(AUTH, "w 1", DATA as never, { isPrivate: true, appendSeries: false }), true);
  assert.deepEqual([calls[0].init.method, calls[0].url], ["POST", "http://rca.test/v1/widgets/w%201/data"]);
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { data: DATA, isPrivate: true, appendSeries: false });

  mock.restoreAll();
  refusal(404, "This widget no longer exists.", "not_found");
  assert.equal(await writeWidgetData(AUTH, "w1", DATA as never, { isPrivate: false, appendSeries: true }), false);

  mock.restoreAll();
  refusal(500, "Something went wrong.", "internal");
  await assert.rejects(writeWidgetData(AUTH, "w1", DATA as never, { isPrivate: false, appendSeries: true }), (error: unknown) => error instanceof ApiError && error.status === 500);
  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(writeWidgetData(AUTH, "w1", DATA as never, { isPrivate: false, appendSeries: false }), (error: unknown) => error instanceof ApiError && error.status === 503);
});

test("a schedule change answers with what moved, and rca-api's 422 is today's 400 message", async () => {
  reply(JSON.stringify({ widget: WIDGET, moved: true, enabledChanged: false }), 200);
  const changed = await changeWidgetSchedule(AUTH, "w1", { enabled: false });
  assert.deepEqual(changed, { ok: true, data: { widget: WIDGET, moved: true, enabledChanged: false } });
  assert.deepEqual([calls[0].init.method, calls[0].url, calls[0].init.body], ["PATCH", "http://rca.test/v1/widgets/w1/schedule", JSON.stringify({ enabled: false })]);

  mock.restoreAll();
  refusal(422, "The request isn't valid.", "invalid_request");
  assert.deepEqual(await changeWidgetSchedule(AUTH, "w1", {}), { ok: false, status: 400, code: "invalid_request", detail: INVALID_SCHEDULE });
  mock.restoreAll();
  refusal(400, "A widget's updates need to repeat.", "bad_schedule");
  assert.deepEqual(await changeWidgetSchedule(AUTH, "w1", {}), { ok: false, status: 400, code: "bad_schedule", detail: "A widget's updates need to repeat." });
  assert.equal(INVALID_SCHEDULE, "Please check the schedule's details.");
});

test("Update now posts to the refresh route and says whether it queued anything", async () => {
  reply('{"queued":false}', 202);
  assert.deepEqual(await refreshWidget(AUTH, "w1"), { ok: true, data: { queued: false } });
  assert.deepEqual([calls[0].init.method, calls[0].url], ["POST", "http://rca.test/v1/widgets/w1/refresh"]);
});

test("the schedule body helper keeps the change, leaves out what the web app adds, and checks only the shape", () => {
  const rule = { kind: "daily", times: ["08:00"] };
  assert.deepEqual(scheduleChangeFromBody({ rule, timezone: "UTC", enabled: false, announce: true, other: 1 }), { change: { rule, timezone: "UTC", enabled: false }, announce: true });
  assert.deepEqual(JSON.stringify(scheduleChangeFromBody({ enabled: true })?.change), '{"enabled":true}');
  assert.equal(scheduleChangeFromBody({})?.announce, false);
  assert.equal(scheduleChangeFromBody({ announce: "yes" })?.announce, false);
  for (const raw of [null, undefined, "x", 5, []]) assert.equal(scheduleChangeFromBody(raw), null, JSON.stringify(raw));
});
