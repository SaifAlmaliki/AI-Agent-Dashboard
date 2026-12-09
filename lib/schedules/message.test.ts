import assert from "node:assert/strict";
import { test } from "node:test";
import { confirmMessage, describePermissions } from "./message.ts";

const rule = { kind: "daily" as const, times: ["08:07"] };
const none = { actions: [], browser: null };

test("the confirmation says when it runs and when it first does", () => {
  assert.equal(
    confirmMessage({ title: "Morning report", rule, timezone: "Europe/Berlin", permissions: none }, "2026-12-10T07:07:00Z"),
    `Scheduled "Morning report": Every day at 8:07 AM (Europe/Berlin). The first run is Thu, Dec 10, 8:07 AM. You can pause or change it under Scheduling in this agent's panel.`,
  );
});

test("a schedule with no next run leaves the first run out", () => {
  const text = confirmMessage({ title: "Once", rule, timezone: "UTC", permissions: none }, null);
  assert.equal(text, `Scheduled "Once": Every day at 8:07 AM (UTC). You can pause or change it under Scheduling in this agent's panel.`);
});

test("what a run may do without asking is named in the confirmation", () => {
  const permissions = { actions: [{ action: "SLACK_SEND_MESSAGE", fixed: [{ name: "channel_id", value: "#news" }] }], browser: "Post the summary on x.com." };
  const text = confirmMessage({ title: "News", rule, timezone: "UTC", permissions }, null);
  assert.ok(text.includes(` Each run will do this without asking: ${describePermissions(permissions)}.`));
  assert.ok(describePermissions(permissions).includes("channel id: #news"));
  assert.ok(describePermissions(permissions).endsWith("In the browser: Post the summary on x.com."));
});
