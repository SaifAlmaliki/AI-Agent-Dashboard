import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { finishTask, FINISH_RETRY_DELAYS_MS } from "./tasks.ts";

const AUTH = { bearer: "run-token" };
let calls: { url: string; body: unknown }[] = [];
let sleeps: number[] = [];
const sleep = async (ms: number) => void sleeps.push(ms);

/** Answers each call with the next of `answers` (the last one repeats); a number is a status, "network" is a refused connection. */
function answer(...answers: (number | "network")[]) {
  mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    const next = answers[Math.min(calls.length, answers.length) - 1];
    if (next === "network") throw new TypeError("fetch failed");
    return next === 204 ? new Response(null, { status: 204 }) : new Response(JSON.stringify({ detail: "No.", code: "no" }), { status: next });
  });
}

beforeEach(() => {
  calls = [];
  sleeps = [];
  process.env.RCA_API_URL = "http://rca.test";
});
afterEach(() => {
  mock.restoreAll();
  delete process.env.RCA_API_URL;
});

test("a lost answer is retried with growing waits until it lands", async () => {
  answer(503, 503, 204);
  await finishTask(AUTH, "t1", { result: "Done." }, { usedBrowser: true }, sleep);
  assert.equal(calls.length, 3);
  assert.deepEqual(sleeps, [1000, 2000]);
  assert.deepEqual(calls[2].body, { result: "Done.", usedBrowser: true, touchedPrivateData: false, actionsTaken: [] });
  assert.equal(calls[2].url, "http://rca.test/v1/tasks/t1/finish");
});

test("a 5xx or an unreachable service is retried too", async () => {
  answer(500, "network", 204);
  await finishTask(AUTH, "t1", { error: "It broke." }, {}, sleep);
  assert.equal(calls.length, 3);
});

test("a refusal is never retried", async () => {
  for (const status of [401, 404, 409, 422]) {
    calls = [];
    mock.restoreAll();
    answer(status);
    const errors = mock.method(console, "error", () => undefined);
    await finishTask(AUTH, "t1", { result: "x" }, {}, sleep);
    assert.equal(calls.length, 1, String(status));
    assert.equal(errors.mock.callCount(), 1, String(status));
    mock.restoreAll();
  }
  assert.deepEqual(sleeps, []);
});

test("it waits 1, 2, 4, 8 and 16 seconds, then gives up and says which task and what it was reporting", async () => {
  assert.deepEqual(FINISH_RETRY_DELAYS_MS, [1000, 2000, 4000, 8000, 16000]);
  answer(503);
  const errors = mock.method(console, "error", () => undefined);
  await finishTask(AUTH, "t9", { error: "It broke." }, {}, sleep);
  assert.equal(calls.length, 6);
  assert.deepEqual(sleeps, FINISH_RETRY_DELAYS_MS);
  assert.equal(errors.mock.callCount(), 1);
  const [message, detail] = errors.mock.calls[0].arguments;
  assert.match(String(message), /report/i);
  assert.deepEqual(detail, { taskId: "t9", outcome: "error", status: 503, code: "no" });
  assert.ok(!JSON.stringify(errors.mock.calls[0].arguments).includes("run-token"));
});
