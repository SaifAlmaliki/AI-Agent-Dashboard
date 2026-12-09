import assert from "node:assert/strict";
import { test } from "node:test";
import { readChatCard, readViewCards, UNREADABLE_CARD } from "./read-card.ts";

const data = {
  headline: { label: "Temp", value: "21", delta: null, direction: null, sentiment: null },
  stats: [{ label: "Wind", value: "3", delta: null, direction: null, sentiment: null }],
  series: { label: "Temp", points: [{ label: "Mon", value: 21 }] },
  items: [{ title: "Todo", subtitle: null, meta: null, url: null, icon: null }],
  parts: [{ label: "A", value: 1, display: null }],
  progress: null,
  note: null,
};
const design = { name: "Plain", theme: "ocean", icon: "sun", logo: null, pattern: "none" };
const proposal = { id: "p1", title: "Weather", subtitle: null, data, designs: [design], schedule: { kind: "interval", minutes: 60 } };
const approval = { id: "a1", app: "gmail", action: "Send email", slug: "GMAIL_SEND_EMAIL", reason: "r", fields: [{ label: "To", value: "a@b.c" }], token: "sealed", expiresAt: "2099-01-01T00:00:00.000Z" };
const scheduleProposal = { id: "s1", target: "task", title: "Digest", brief: "b", rule: { kind: "daily", times: ["08:00"] }, timezone: "UTC", useBrowser: false, widgetId: null, replaces: false };
const result = {
  kind: "result",
  card: {
    title: "Mail",
    summary: null,
    app: "gmail",
    blocks: [
      { kind: "list", items: [{ title: "Hi", subtitle: null, meta: "now", url: null, ref: "1" }] },
      { kind: "fields", fields: [{ label: "From", value: "a" }] },
      { kind: "table", columns: ["a"], rows: [["1"]] },
      { kind: "text", text: "ok" },
    ],
  },
};

const good = [
  { kind: "connect", app: "gmail", reason: "mail", reconnect: false },
  { kind: "approval", approval },
  { kind: "approval", approval: { ...approval, token: "" }, outcome: { status: "approved", ok: null, message: null } },
  { kind: "approval", approval: { ...approval, token: "" }, outcome: { status: "declined" } },
  { kind: "approval", approval: { ...approval, token: "" }, outcome: { status: "expired" } },
  result,
  { kind: "widget_offer", title: "Weather", reason: "often" },
  { kind: "widget_designs", proposal },
  { kind: "widget_designs", proposal: { ...proposal, schedule: null, edit: { widgetId: "w", changes: ["design"] } }, outcome: { status: "added", chosen: 0 } },
  { kind: "widget_designs", proposal, outcome: { status: "gone" } },
  { kind: "schedule", proposal: scheduleProposal },
  { kind: "schedule", proposal: { ...scheduleProposal, target: "widget", brief: null, permissions: { actions: [{ action: "X", fixed: [{ name: "n", value: "v" }] }], browser: null } }, outcome: { status: "confirmed" } },
];

test("a good card of each kind comes back unchanged", () => {
  for (const card of good) assert.equal(readChatCard(card), card, JSON.stringify(card).slice(0, 80));
});

test("cards saved with legacy fields still read, and keep them", () => {
  const layout = { main: [{ type: "chart", chartForm: "bars" }], side: [] };
  const legacy = { kind: "widget_designs", proposal: { ...proposal, cadence: "hourly", designs: [{ ...design, layouts: { medium: layout }, medium: layout }] } };
  assert.equal(readChatCard(legacy), legacy);
});

test("an unknown kind, or something that is not a card, is unreadable", () => {
  for (const value of [{ kind: "poll", title: "x" }, { title: "no kind" }, "stray", null, undefined, 7, [], {}]) {
    assert.equal(readChatCard(value), null, JSON.stringify(value));
  }
});

test("a missing nested payload is unreadable", () => {
  for (const value of [
    { kind: "result" },
    { kind: "result", card: { title: "x" } },
    { kind: "result", card: { ...result.card, blocks: [{ kind: "table", columns: ["a"] }] } },
    { kind: "widget_designs" },
    { kind: "widget_designs", proposal: { id: "p", title: "t" } },
    { kind: "widget_designs", proposal: { ...proposal, designs: [{ name: "no look" }] } },
    { kind: "widget_designs", proposal: { ...proposal, data: { stats: [] } } },
    { kind: "widget_designs", proposal: { ...proposal, schedule: { kind: "yearly" } } },
    { kind: "schedule", proposal: { id: "s", title: "t" } },
    { kind: "schedule", proposal: { ...scheduleProposal, rule: { kind: "yearly" } } },
    { kind: "schedule", proposal: { ...scheduleProposal, target: "everything" } },
    { kind: "widget_offer", title: "Weather" },
    { kind: "connect", app: "gmail", reason: "r" },
  ]) {
    assert.equal(readChatCard(value), null, JSON.stringify(value).slice(0, 80));
  }
});

test("a malformed approval is unreadable, so it never gets an Approve button", () => {
  for (const value of [
    { kind: "approval", approval: "oops" },
    { kind: "approval" },
    { kind: "approval", approval: { ...approval, fields: undefined } },
    { kind: "approval", approval: { ...approval, fields: [{ label: "x" }] } },
    { kind: "approval", approval: { ...approval, token: undefined } },
    { kind: "approval", approval: { ...approval, action: 3 } },
    { kind: "approval", approval, outcome: { status: "maybe" } },
    { kind: "approval", approval, outcome: "approved" },
  ]) {
    assert.equal(readChatCard(value), null, JSON.stringify(value).slice(0, 80));
  }
});

test("readViewCards keeps the order and puts a placeholder where a card can't be read", () => {
  const cards = readViewCards([good[0], { kind: "poll" }, good[6]]);
  assert.deepEqual(cards, [good[0], UNREADABLE_CARD, good[6]]);
  assert.deepEqual(readViewCards("not a list"), []);
  assert.deepEqual(readViewCards(undefined), []);
});
