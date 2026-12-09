import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { taskMessageText } from "./protocol.ts";

type Vector = { task: { title: string; result: string | null; error: string | null; source?: string }; expected: string };

const vectors: Vector[] = JSON.parse(readFileSync("services/rca-service/tests/fixtures/task_message_vectors.json", "utf8"));

test("every vector matches", () => {
  assert.ok(vectors.length > 0);
  for (const { task, expected } of vectors) assert.equal(taskMessageText(task), expected, task.title);
});
