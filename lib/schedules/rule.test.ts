import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { cronsFor, defaultWidgetRule, nextRunAfter, ruleProblem, type ScheduleRule } from "./rule.ts";

// The Python port (services/rca-service/src/rca/domains/schedules/rule.py) runs the same file.
const vectors = JSON.parse(readFileSync("services/rca-service/tests/fixtures/schedule_vectors.json", "utf8")) as {
  next_run_after: { rule: ScheduleRule; timezone: string; seed: string; after: string; expected: string | null }[];
  rule_problem: { rule: ScheduleRule; timezone: string; seed: string; now: string; expected: string | null }[];
  crons_for: { rule: ScheduleRule; seed: string; expected: string[] }[];
  default_widget_rule: { seed: string; expected: ScheduleRule }[];
};

test("every vector matches today's TS", () => {
  assert.ok(vectors.next_run_after.length > 0 && vectors.rule_problem.length > 0 && vectors.crons_for.length > 0 && vectors.default_widget_rule.length > 0);
  for (const { rule, timezone, seed, after, expected } of vectors.next_run_after) {
    const next = nextRunAfter(rule, timezone, seed, new Date(after));
    assert.equal(next ? next.toISOString() : null, expected, `nextRunAfter ${JSON.stringify({ rule, timezone, seed, after })}`);
  }
  for (const { rule, timezone, seed, now, expected } of vectors.rule_problem) {
    assert.equal(ruleProblem(rule, timezone, seed, new Date(now)) ?? null, expected, `ruleProblem ${JSON.stringify({ rule, timezone, now })}`);
  }
  for (const { rule, seed, expected } of vectors.crons_for) {
    assert.deepEqual(cronsFor(rule, seed), expected, `cronsFor ${JSON.stringify({ rule, seed })}`);
  }
  for (const { seed, expected } of vectors.default_widget_rule) {
    assert.deepEqual(defaultWidgetRule(seed), expected, `defaultWidgetRule ${JSON.stringify(seed)}`);
  }
});
