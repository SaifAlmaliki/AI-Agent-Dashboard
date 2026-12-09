import assert from "node:assert/strict";
import { test } from "node:test";
import { buildModelHistory, type ModelRow } from "./history.ts";
import type { ScheduleProposal } from "../schedules/rule.ts";
import type { WidgetDesign, WidgetProposal } from "../widgets/spec.ts";
import type { ChatCard } from "./protocol.ts";

/** Rows come newest first, as the API sends them. */
const row = (over: Partial<ModelRow> = {}): ModelRow => ({ role: "user", content: "hi", attachments: [], logins: [], cards: [], workLog: null, failed: false, ...over });

const resultCard: Extract<ChatCard, { kind: "result" }> = { kind: "result", card: { title: "Mail", summary: null, app: "gmail", blocks: [] } };
const login = { url: "https://example.com", reason: "sign in" };

test("keeps the newest within 200k chars", () => {
  const letters = ["a", "b", "c", "d", "e", "f"];
  // Newest first: 6 messages of 40 000 chars, the longest a message may be, so only 5 fit.
  const rows = letters.map((letter) => row({ content: letter.repeat(40_000) }));
  const history = buildModelHistory(rows);
  assert.equal(history.length, 5);
  assert.deepEqual(history.map((message) => message.content[0]), ["e", "d", "c", "b", "a"]);
});

test("cuts one message at 40k chars", () => {
  const [message] = buildModelHistory([row({ content: "x".repeat(50_000) })]);
  assert.equal(message.content.length, 40_000);
});

test("drops leading agent turns", () => {
  const history = buildModelHistory([row({ role: "user", content: "question" }), row({ role: "agent", content: "second" }), row({ role: "agent", content: "first" })]);
  assert.deepEqual(history, [{ role: "user", content: "question", attachments: [] }]);
  assert.deepEqual(buildModelHistory([row({ role: "agent", content: "only" })]), []);
  assert.deepEqual(buildModelHistory([]), []);
});

test("skips agent turns with nothing to say and keeps attachments", () => {
  const history = buildModelHistory([
    row({ role: "agent", content: "" }),
    row({ role: "user", content: "look", attachments: ["a.pdf"] }),
  ]);
  assert.deepEqual(history, [{ role: "user", content: "look", attachments: ["a.pdf"] }]);
});

test("adds result cards as text", () => {
  const rows = [
    row({
      role: "agent",
      content: "Here",
      cards: [
        resultCard,
        { kind: "widget_offer", title: "Weather", reason: "often" },
        { kind: "connect", app: "gmail", reason: "mail", reconnect: false },
      ],
    }),
    row({ content: "show me my mail" }),
  ];
  const [, reply] = buildModelHistory(rows);
  assert.equal(reply.content, `Here\n\n[Card shown to the user: ${JSON.stringify(resultCard.card)}]\n\n[You showed a card asking whether the user wants a widget for: Weather.]`);
});

test("describes proposals and schedules, and never an approval token", () => {
  const design: WidgetDesign = { name: "Plain", theme: "ocean", icon: "sun", logo: null, pattern: "none" };
  const data = { headline: null, stats: [], series: null, items: [], parts: [], progress: null, note: null };
  const proposal: WidgetProposal = { id: "p", title: "Weather", subtitle: null, data, designs: [design, { ...design, name: "Bold" }], schedule: null };
  const schedule: ScheduleProposal = { id: "s", target: "task", title: "Digest", brief: "b", rule: { kind: "daily", times: ["08:00"] }, timezone: "UTC", useBrowser: false, widgetId: null, replaces: false };
  const approval = { id: "a", app: "gmail", action: "Send", slug: "S", reason: "r", fields: [], token: "SEALED-TOKEN", expiresAt: "2099-01-01T00:00:00.000Z" };
  const [, reply] = buildModelHistory([
    row({
      role: "agent",
      content: "",
      cards: [
        { kind: "widget_designs", proposal },
        { kind: "widget_designs", proposal: { ...proposal, edit: { widgetId: "w", changes: ["design"] } } },
        { kind: "schedule", proposal: schedule },
        { kind: "schedule", proposal: { ...schedule, target: "widget" } },
        { kind: "approval", approval },
      ],
    }),
    row({ content: "go" }),
  ]);
  assert.ok(!reply.content.includes("SEALED-TOKEN"));
  assert.deepEqual(reply.content.split("\n\n"), [
    `[You showed 2 widget designs for "Weather": Plain, Bold. The user picks on the card.]`,
    `[You showed a proposed change to the widget "Weather" (Plain, Bold). Only the user can apply it, on the card.]`,
    `[You showed a form to schedule "Digest": Every day at 8:00 AM, UTC. It isn't scheduled until the user confirms on the card, and they may change the details.]`,
    `[You showed the update schedule of the widget "Digest": Every day at 8:00 AM, UTC. The user can change it on the card.]`,
  ]);
});
test("adds at most 3 work logs from replies that waited", () => {
  const waited = (n: number) => row({ role: "agent", content: `reply ${n}`, workLog: `log ${n}`, ...(n % 2 ? { logins: [login] } : { cards: [{ kind: "widget_offer", title: "t", reason: "r" }] }) });
  const noWait = row({ role: "agent", content: "plain", workLog: "log plain", cards: [resultCard] });
  // Newest first: the plain reply's log never counts, and of the five that waited only the newest three do.
  const rows = [noWait, waited(5), waited(4), waited(3), waited(2), waited(1), row({ content: "first" })];
  const history = buildModelHistory(rows);
  const withLog = history.filter(({ content }) => content.includes("log "));
  assert.deepEqual(withLog.map(({ content }) => content.split("\n\n").at(-1)), ["log 3", "log 4", "log 5"]);
  assert.ok(!history.some(({ content }) => content.includes("log plain")));
});
