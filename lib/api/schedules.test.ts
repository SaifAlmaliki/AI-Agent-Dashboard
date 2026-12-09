import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { ApiError } from "./client.ts";
import { answerFromBody, answerSchedule, changeFromBody, changeSchedule, deleteSchedule, getSchedule, getSchedulingView, INVALID_SCHEDULE_DETAILS, listActiveSchedules, proposeSchedule } from "./schedules.ts";

const AUTH = { bearer: "t" };
const RULE = { kind: "daily" as const, times: ["08:00"] };
const NOTHING = { actions: [], browser: null };
const EDITS = { title: "Report", brief: "Read it.", rule: RULE, timezone: "UTC", useBrowser: false, widgetId: null, permissions: NOTHING };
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

test("a proposal is posted to the agent, and rca-api's refusals come back as they are", async () => {
  reply('{"id":"s1"}', 201);
  const proposal = { title: "Report", brief: "Read it.", rule: RULE, timezone: "UTC", useBrowser: false, isPrivate: false, widgetId: null, replacesScheduleId: null };
  assert.deepEqual(await proposeSchedule(AUTH, "a 1", proposal), { ok: true, data: { id: "s1" } });
  assert.deepEqual([calls[0].init.method, calls[0].url], ["POST", "http://rca.test/v1/agents/a%201/schedule-proposals"]);
  assert.deepEqual(JSON.parse(calls[0].init.body as string), proposal);

  mock.restoreAll();
  refusal(409, "This agent has the most scheduled tasks it can have. Delete one first.", "limit_reached");
  assert.deepEqual(await proposeSchedule(AUTH, "a1", proposal), { ok: false, status: 409, code: "limit_reached", detail: "This agent has the most scheduled tasks it can have. Delete one first." });
});

test("getSchedule gives undefined for a schedule that isn't there and throws for anything else", async () => {
  refusal(404, "This schedule no longer exists.", "not_found");
  assert.equal(await getSchedule(AUTH, "s1"), undefined);
  mock.restoreAll();
  refusal(500, "Something went wrong.", "internal");
  await assert.rejects(getSchedule(AUTH, "s1"), (error: unknown) => error instanceof ApiError && error.status === 500);
});

test("the active schedules and the panel's view are plain reads with their query", async () => {
  reply("[]", 200);
  assert.deepEqual(await listActiveSchedules(AUTH, "a1"), []);
  mock.restoreAll();
  reply('{"widgets":[],"tasks":[],"runs":[],"hasMoreRuns":false}', 200);
  assert.deepEqual(await getSchedulingView(AUTH, "a1", 50), { widgets: [], tasks: [], runs: [], hasMoreRuns: false });
  assert.deepEqual(
    calls.map((call) => [call.init.method, call.url]),
    [
      ["GET", "http://rca.test/v1/agents/a1/schedules?status=active"],
      ["GET", "http://rca.test/v1/agents/a1/scheduling?runs=50"],
    ],
  );
  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(getSchedulingView(AUTH, "a1", 20), (error: unknown) => error instanceof ApiError && error.status === 503);
});

test("confirming gives the schedule and its first run, declining gives declined, and a 409 stays a 409", async () => {
  reply(JSON.stringify({ schedule: { id: "s1", title: "Report" }, nextRunAt: "2026-12-10T08:00:00Z" }), 200);
  assert.deepEqual(await answerSchedule(AUTH, "s1", { answer: "confirm", schedule: EDITS }), { ok: true, data: { schedule: { id: "s1", title: "Report" } as never, nextRunAt: "2026-12-10T08:00:00Z" } });
  assert.deepEqual([calls[0].init.method, calls[0].url], ["POST", "http://rca.test/v1/schedules/s1/confirm"]);
  assert.deepEqual(JSON.parse(calls[0].init.body as string), { answer: "confirm", schedule: EDITS });

  mock.restoreAll();
  reply('{"declined":true}', 200);
  assert.deepEqual(await answerSchedule(AUTH, "s1", { answer: "decline" }), { ok: true, data: { declined: true } });

  mock.restoreAll();
  refusal(409, "You've already confirmed this schedule.", "already_confirmed");
  assert.deepEqual(await answerSchedule(AUTH, "s1", { answer: "decline" }), { ok: false, status: 409, code: "already_confirmed", detail: "You've already confirmed this schedule." });
});

test("rca-api's 422 for a form it refuses becomes today's 400 message", async () => {
  refusal(422, "The request isn't valid.", "invalid_request");
  assert.deepEqual(await answerSchedule(AUTH, "s1", { answer: "confirm", schedule: EDITS }), { ok: false, status: 400, code: "invalid_request", detail: INVALID_SCHEDULE_DETAILS });
  assert.deepEqual(await changeSchedule(AUTH, "s1", EDITS), { ok: false, status: 400, code: "invalid_request", detail: INVALID_SCHEDULE_DETAILS });
  assert.equal(INVALID_SCHEDULE_DETAILS, "Please check the schedule's details.");
});

test("changing and deleting go to the schedule with the body rca-api wants", async () => {
  reply(JSON.stringify({ id: "s1", enabled: false }), 200);
  assert.deepEqual(await changeSchedule(AUTH, "s1", { enabled: false }), { ok: true, data: { id: "s1", enabled: false } as never });
  mock.restoreAll();
  reply(null, 204);
  await deleteSchedule(AUTH, "s 1");
  assert.deepEqual(
    calls.map((call) => [call.init.method, call.url, call.init.body]),
    [
      ["PATCH", "http://rca.test/v1/schedules/s1", JSON.stringify({ enabled: false })],
      ["DELETE", "http://rca.test/v1/schedules/s%201", undefined],
    ],
  );
});

test("the body helpers only check the shape and leave the values to rca-api", () => {
  assert.deepEqual(answerFromBody({ answer: "decline" }), { answer: "decline" });
  assert.deepEqual(changeFromBody({ enabled: true }), { enabled: true });
  for (const raw of [null, undefined, "x", 5, []]) {
    assert.equal(answerFromBody(raw), null, JSON.stringify(raw));
    assert.equal(changeFromBody(raw), null, JSON.stringify(raw));
  }
});
