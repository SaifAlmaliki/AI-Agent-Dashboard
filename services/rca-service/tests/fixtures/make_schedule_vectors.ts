/**
 * Builds schedule_vectors.json from lib/schedules/rule.ts, the TypeScript rules as they behave today.
 * The Python port (src/rca/domains/schedules/rule.py) and lib/schedules/rule.test.ts both run these rows.
 * Regenerate from the repo root:
 * `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON services/rca-service/tests/fixtures/make_schedule_vectors.ts`
 * (the flag is the one `npm test` uses; the repo's package.json has no "type").
 */
import { writeFileSync } from "node:fs";
import { cronsFor, defaultWidgetRule, nextRunAfter, ruleProblem, type ScheduleRule } from "../../../../lib/schedules/rule.ts";

const OUTPUT = new URL("./schedule_vectors.json", import.meta.url);

const SEED_A = "3f2b8c1e-9a47-4d6e-b1a2-7c5d0e8f9a13";
const SEED_B = "c9d4e7a2-51b8-4f03-8e6a-2d1b7f40a5c6";
const SEED_ZERO = "00000000-0000-0000-0000-000000000000";
// `for (const char of seed)` walks code points, so an astral character counts as its high surrogate only
const SEED_ASTRAL = "📈-widget-é";
const SEEDS = [SEED_A, SEED_B, SEED_ZERO, "", "a", SEED_ASTRAL, "x".repeat(200)];

const BERLIN = "Europe/Berlin";
const NEW_YORK = "America/New_York";
const KOLKATA = "Asia/Kolkata";
const UTC = "UTC";

const once = (date: string, time: string): ScheduleRule => ({ kind: "once", date, time });
const interval = (minutes: 15 | 30 | 60 | 120 | 360 | 720): ScheduleRule => ({ kind: "interval", minutes });
const daily = (...times: string[]): ScheduleRule => ({ kind: "daily", times });
const weekly = (days: number[], time: string): ScheduleRule => ({ kind: "weekly", days, time });
const monthly = (day: number, time: string): ScheduleRule => ({ kind: "monthly", day, time });

type NextCase = { rule: ScheduleRule; timezone: string; seed: string; after: string };

function nextCases(): NextCase[] {
  const cases: NextCase[] = [];
  const add = (rule: ScheduleRule, timezone: string, seed: string, ...afters: string[]) => {
    for (const after of afters) cases.push({ rule, timezone, seed, after });
  };

  // once: daylight saving gaps and repeats, past, equal to now, a hair before, overflowing dates
  add(once("2026-03-29", "02:30"), BERLIN, SEED_A, "2026-03-28T00:00:00.000Z", "2026-03-29T00:30:00.000Z", "2026-03-29T01:30:00.000Z");
  add(once("2026-03-29", "03:30"), BERLIN, SEED_A, "2026-03-28T00:00:00.000Z");
  add(once("2026-10-25", "02:30"), BERLIN, SEED_A, "2026-10-24T00:00:00.000Z", "2026-10-25T00:30:00.000Z", "2026-10-25T01:00:00.000Z");
  add(once("2026-10-25", "02:00"), BERLIN, SEED_A, "2026-10-24T00:00:00.000Z");
  add(once("2026-11-01", "01:30"), NEW_YORK, SEED_A, "2026-10-31T00:00:00.000Z", "2026-11-01T05:30:00.000Z", "2026-11-01T06:15:00.000Z");
  add(once("2026-03-08", "02:30"), NEW_YORK, SEED_A, "2026-03-07T00:00:00.000Z");
  add(once("2026-03-08", "03:00"), NEW_YORK, SEED_A, "2026-03-07T00:00:00.000Z");
  add(once("2026-06-15", "09:00"), KOLKATA, SEED_A, "2026-06-14T00:00:00.000Z", "2026-06-15T03:29:59.999Z", "2026-06-15T03:30:00.000Z", "2026-06-15T03:30:00.001Z");
  add(once("2026-06-15", "09:00"), UTC, SEED_A, "2026-06-15T08:59:59.999Z", "2026-06-15T09:00:00.000Z");
  add(once("2026-01-10", "08:00"), BERLIN, SEED_A, "2026-12-09T10:00:00.000Z");
  add(once("2025-07-04", "12:00"), NEW_YORK, SEED_A, "2026-12-09T10:00:00.000Z");
  add(once("2028-01-01", "00:00"), BERLIN, SEED_A, "2026-12-09T10:00:00.000Z");
  add(once("2026-02-30", "10:00"), UTC, SEED_A, "2026-02-01T00:00:00.000Z");
  add(once("2026-04-31", "10:00"), BERLIN, SEED_A, "2026-04-01T00:00:00.000Z");
  add(once("2026-12-31", "23:59"), BERLIN, SEED_A, "2026-12-31T00:00:00.000Z");
  add(once("2026-01-01", "00:00"), NEW_YORK, SEED_A, "2025-12-31T00:00:00.000Z");
  add(once("0099-06-15", "10:00"), UTC, SEED_A, "1999-01-01T00:00:00.000Z"); // Date.UTC reads years 0-99 as 1900-1999
  add(once("2026-06-15", "10:00"), "europe/berlin", SEED_A, "2026-06-01T00:00:00.000Z");

  // daily: the same wall-clock time across both changes, several times and minutes per day
  add(daily("02:30"), BERLIN, SEED_A, "2026-03-27T12:00:00.000Z", "2026-03-28T12:00:00.000Z", "2026-03-29T00:30:00.000Z", "2026-03-29T12:00:00.000Z");
  add(daily("02:30"), BERLIN, SEED_A, "2026-10-24T12:00:00.000Z", "2026-10-25T00:30:00.000Z", "2026-10-25T01:30:00.000Z", "2026-10-25T12:00:00.000Z");
  add(daily("01:30"), NEW_YORK, SEED_A, "2026-10-31T12:00:00.000Z", "2026-11-01T05:30:00.000Z", "2026-11-01T06:30:00.000Z", "2026-11-01T12:00:00.000Z");
  add(daily("02:30"), NEW_YORK, SEED_A, "2026-03-07T12:00:00.000Z", "2026-03-08T12:00:00.000Z");
  add(daily("00:00", "12:00"), KOLKATA, SEED_A, "2026-06-10T18:29:59.999Z", "2026-06-10T18:30:00.000Z", "2026-06-10T06:29:59.999Z");
  add(daily("08:07", "18:07"), BERLIN, SEED_A, "2026-12-09T10:00:00.000Z", "2026-12-09T17:07:00.000Z", "2026-12-09T17:07:00.001Z");
  add(daily("18:30", "08:00", "18:00", "08:30"), NEW_YORK, SEED_B, "2026-06-10T21:00:00.000Z", "2026-06-11T22:30:00.000Z");
  add(daily("23:59"), UTC, SEED_A, "2026-12-31T23:58:00.000Z", "2026-12-31T23:59:00.000Z");
  add(daily("08:05", "08:05"), UTC, SEED_A, "2026-06-10T00:00:00.000Z");

  // weekly: unsorted and repeated days, Sundays that carry the changes
  add(weekly([0], "02:30"), BERLIN, SEED_A, "2026-03-22T00:00:00.000Z", "2026-03-28T00:00:00.000Z", "2026-03-29T12:00:00.000Z");
  add(weekly([0], "02:30"), BERLIN, SEED_A, "2026-10-18T12:00:00.000Z", "2026-10-24T00:00:00.000Z", "2026-10-25T12:00:00.000Z");
  add(weekly([0], "01:30"), NEW_YORK, SEED_A, "2026-10-27T00:00:00.000Z", "2026-10-31T00:00:00.000Z", "2026-11-01T06:30:00.000Z");
  add(weekly([0], "02:30"), NEW_YORK, SEED_A, "2026-03-01T12:00:00.000Z", "2026-03-07T00:00:00.000Z");
  add(weekly([3, 1, 3, 0], "09:15"), BERLIN, SEED_A, "2026-12-09T10:00:00.000Z", "2026-12-06T08:15:00.000Z");
  add(weekly([6, 0], "06:00"), KOLKATA, SEED_A, "2026-12-09T10:00:00.000Z", "2026-12-12T00:29:59.999Z");
  add(weekly([0, 1, 2, 3, 4, 5, 6], "00:00"), UTC, SEED_A, "2026-12-31T23:00:00.000Z");

  // monthly: day 28 (every month has one), month and year ends, a day that carries a change
  add(monthly(28, "23:30"), BERLIN, SEED_A, "2026-02-01T00:00:00.000Z", "2026-02-27T22:29:59.999Z", "2026-02-28T22:30:00.000Z", "2026-12-28T22:30:00.000Z");
  add(monthly(28, "02:30"), BERLIN, SEED_A, "2026-03-01T00:00:00.000Z", "2026-03-28T01:30:00.000Z");
  add(monthly(28, "00:00"), UTC, SEED_A, "2026-12-28T00:00:00.000Z", "2027-02-28T00:00:00.000Z");
  add(monthly(8, "02:30"), NEW_YORK, SEED_A, "2026-03-01T00:00:00.000Z", "2026-03-08T12:00:00.000Z");
  add(monthly(1, "01:30"), NEW_YORK, SEED_A, "2026-10-02T00:00:00.000Z", "2026-11-01T05:30:00.000Z", "2026-11-01T06:30:00.000Z");
  add(monthly(25, "02:30"), BERLIN, SEED_A, "2026-10-01T00:00:00.000Z");
  add(monthly(1, "05:30"), KOLKATA, SEED_A, "2026-12-09T10:00:00.000Z");

  // interval: across local midnight, across both changes, every step, ms precision
  add(interval(15), BERLIN, SEED_A, "2026-06-10T21:50:00.000Z", "2026-06-10T22:00:00.000Z", "2026-06-10T22:05:00.000Z", "2026-06-10T10:07:30.500Z");
  add(interval(15), UTC, SEED_A, "2026-06-10T23:55:00.000Z", "2026-12-31T23:59:59.999Z");
  add(interval(15), BERLIN, SEED_B, "2026-03-29T00:50:00.000Z", "2026-03-29T01:00:00.000Z", "2026-10-25T00:50:00.000Z", "2026-10-25T01:55:00.000Z");
  add(interval(15), NEW_YORK, SEED_A, "2026-03-08T06:50:00.000Z", "2026-11-01T05:50:00.000Z", "2026-11-01T06:50:00.000Z");
  add(interval(15), KOLKATA, SEED_A, "2026-06-10T18:20:00.000Z", "2026-06-10T18:29:59.999Z");
  add(interval(30), BERLIN, SEED_A, "2026-03-29T00:40:00.000Z", "2026-10-25T00:40:00.000Z");
  add(interval(30), UTC, SEED_B, "2026-06-10T10:00:00.000Z");
  add(interval(60), BERLIN, SEED_A, "2026-03-29T00:10:00.000Z", "2026-03-28T22:30:00.000Z", "2026-10-25T00:10:00.000Z");
  add(interval(60), NEW_YORK, SEED_B, "2026-06-10T10:00:00.000Z", "2026-11-01T04:10:00.000Z");
  add(interval(120), BERLIN, SEED_A, "2026-03-28T22:30:00.000Z", "2026-03-29T00:50:00.000Z", "2026-10-24T21:30:00.000Z", "2026-10-25T00:10:00.000Z");
  add(interval(120), NEW_YORK, SEED_A, "2026-03-08T05:00:00.000Z", "2026-11-01T04:00:00.000Z");
  add(interval(360), BERLIN, SEED_B, "2026-03-28T22:30:00.000Z", "2026-03-29T00:10:00.000Z", "2026-10-25T00:10:00.000Z");
  add(interval(360), KOLKATA, SEED_A, "2026-06-10T10:00:00.000Z");
  add(interval(720), BERLIN, SEED_A, "2026-03-28T22:30:00.000Z", "2026-03-29T09:59:00.000Z", "2026-10-25T09:59:00.000Z");
  add(interval(720), NEW_YORK, SEED_ZERO, "2026-12-31T12:00:00.000Z");
  add(interval(30), UTC, SEED_ASTRAL, "2026-06-10T10:00:00.000Z");
  add(interval(60), UTC, "", "2026-06-10T10:00:00.000Z");
  return cases;
}

type ProblemCase = { rule: ScheduleRule; timezone: string; seed: string; now: string };

function problemCases(): ProblemCase[] {
  const cases: ProblemCase[] = [];
  const NOW = "2026-12-09T10:00:00.000Z";
  const add = (rule: ScheduleRule, timezone: string, now = NOW, seed = SEED_A) => cases.push({ rule, timezone, seed, now });

  for (const timezone of ["Mars/Olympus", "", "Europe/Berlin ", "Not a zone"]) {
    add(daily("08:00"), timezone);
    add(once("2027-01-10", "08:00"), timezone);
    add(once("2026-02-30", "08:00"), timezone);
  }
  // UTC offsets are not zones the server knows: Intl takes them, the rules must refuse them
  for (const timezone of ["+02:00", "-05:30", "+0200", "+02", "-0530", "\u221205:00", "Factory", "factory", "FACTORY", "Z"]) {
    add(daily("08:00"), timezone);
    add(once("2027-01-10", "08:00"), timezone);
  }
  for (const timezone of [BERLIN, NEW_YORK, KOLKATA, UTC, "europe/berlin", "Etc/GMT+1", "US/Pacific", "Asia/Calcutta"]) add(daily("08:00"), timezone);
  add(interval(15), BERLIN);
  add(weekly([0], "02:30"), BERLIN);
  add(monthly(28, "23:30"), NEW_YORK);

  add(once("2026-02-30", "08:00"), BERLIN);
  add(once("2026-04-31", "08:00"), BERLIN);
  add(once("2026-06-31", "08:00"), BERLIN);
  add(once("2026-09-31", "08:00"), UTC);
  add(once("2026-11-31", "08:00"), UTC);
  add(once("2026-02-29", "08:00"), UTC);
  add(once("2028-02-29", "08:00"), UTC);
  add(once("2028-02-29", "08:00"), UTC, "2028-02-01T00:00:00.000Z");
  add(once("2026-02-31", "08:00"), NEW_YORK);

  add(once("2025-07-04", "12:00"), NEW_YORK);
  add(once("2026-12-09", "09:59"), UTC);
  add(once("2026-12-09", "10:00"), UTC);
  add(once("2026-12-09", "10:01"), UTC);
  add(once("2026-12-09", "11:00"), BERLIN);
  add(once("2026-12-09", "12:00"), KOLKATA);
  add(once("2027-01-10", "08:00"), BERLIN);
  add(once("2026-03-29", "02:30"), BERLIN, "2026-03-28T00:00:00.000Z");
  add(once("2026-10-25", "02:30"), BERLIN, "2026-10-24T00:00:00.000Z");
  add(once("2026-11-01", "01:30"), NEW_YORK, "2026-10-30T00:00:00.000Z");

  // the one-year limit: exactly 365 days is allowed, a millisecond more is not
  add(once("2027-12-09", "10:00"), UTC);
  add(once("2027-12-09", "10:00"), UTC, "2026-12-09T09:59:59.999Z");
  add(once("2027-12-09", "10:00"), UTC, "2026-12-09T10:00:00.001Z");
  add(once("2027-12-09", "10:01"), UTC);
  add(once("2028-01-01", "00:00"), BERLIN);
  add(once("2027-03-28", "02:30"), BERLIN, "2026-12-09T10:00:00.000Z");
  add(once("2027-03-28", "02:30"), BERLIN, "2027-03-27T00:00:00.000Z");
  add(once("2026-12-31", "23:59"), NEW_YORK);

  // the last day the date schema accepts: past the end of Python's datetime, still "too far ahead"
  for (const timezone of [NEW_YORK, BERLIN, KOLKATA, UTC]) add(once("9999-12-31", "23:59"), timezone);
  add(once("9999-12-31", "00:00"), NEW_YORK);
  return cases;
}

const nextRunAfterRows = nextCases().map(({ rule, timezone, seed, after }) => {
  const next = nextRunAfter(rule, timezone, seed, new Date(after));
  return { rule, timezone, seed, after, expected: next ? next.toISOString() : null };
});

const ruleProblemRows = problemCases().map(({ rule, timezone, seed, now }) => ({
  rule,
  timezone,
  seed,
  now,
  expected: ruleProblem(rule, timezone, seed, new Date(now)) ?? null,
}));

const cronRules: ScheduleRule[] = [
  once("2026-12-05", "08:05"),
  once("2026-01-31", "23:59"),
  once("2026-02-30", "00:00"),
  interval(15),
  interval(30),
  interval(60),
  interval(120),
  interval(360),
  interval(720),
  daily("08:00"),
  daily("08:05", "18:05"),
  daily("08:00", "18:30"),
  daily("18:30", "08:00", "18:00", "08:30"),
  daily("23:00", "01:00", "07:00", "13:00"),
  daily("08:00", "08:00"),
  weekly([1, 3, 5], "09:05"),
  weekly([3, 1, 3, 0], "00:00"),
  weekly([0, 1, 2, 3, 4, 5, 6], "23:59"),
  monthly(1, "00:00"),
  monthly(28, "23:30"),
];
const cronsForRows = cronRules.flatMap((rule) => SEEDS.map((seed) => ({ rule, seed, expected: cronsFor(rule, seed) })));

const defaultWidgetRuleRows = [...SEEDS, "widget-1", "widget-2", "é", "Z".repeat(7), "日本語", "😀😀😀"].map((seed) => ({ seed, expected: defaultWidgetRule(seed) }));

const groups = {
  next_run_after: nextRunAfterRows,
  rule_problem: ruleProblemRows,
  crons_for: cronsForRows,
  default_widget_rule: defaultWidgetRuleRows,
};

const body = Object.entries(groups)
  .map(([name, rows]) => `  ${JSON.stringify(name)}: [\n${rows.map((row) => `    ${JSON.stringify(row)}`).join(",\n")}\n  ]`)
  .join(",\n");
writeFileSync(OUTPUT, `{\n${body}\n}\n`, "utf8");
console.log(Object.entries(groups).map(([name, rows]) => `${name}: ${rows.length}`).join("\n"));
