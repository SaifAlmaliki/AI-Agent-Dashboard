import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { areJobsAvailable } from "./jobs.ts";

const KEYS = ["JOBS_API_URL", "JOBS_API_KEY", "JOBS_TARGET_URL", "NEXT_PUBLIC_APP_URL"] as const;
const saved = Object.fromEntries(KEYS.map((key) => [key, process.env[key]]));

afterEach(() => {
  for (const key of KEYS) {
    if (saved[key] === undefined) delete process.env[key];
    else process.env[key] = saved[key];
  }
});

test("areJobsAvailable is false even with Jobs configured for a public https target", () => {
  process.env.JOBS_API_URL = "https://jobs.example.com/api";
  process.env.JOBS_API_KEY = "key";
  process.env.JOBS_TARGET_URL = "https://app.example.com";
  process.env.NEXT_PUBLIC_APP_URL = "https://app.example.com";
  assert.equal(areJobsAvailable(), false);
});
