import assert from "node:assert/strict";
import { test } from "node:test";
import { features, hero, heroImage, landingFaqs, landingPlainText, safety, sourceStrip, steps, templates } from "./copy.ts";

const banned = ["MRR", "Signups", "Churn", "Sales Owl", "HubSpot", "credit card", "Ready in 2 minutes", "#sales", "inbox", "revenue"];

test("landing copy states the knowledge twin and skips the sales story", () => {
  const text = landingPlainText(26);
  for (const word of banned) {
    assert.equal(text.toLowerCase().includes(word.toLowerCase()), false, word);
  }
  assert.match(text, /Find the cause on the line/);
  assert.match(text, /OPC UA and MQTT/);
  assert.match(text, /Connects to the line you already run/);
  assert.match(text, /One twin\. The logs behind the cause\./);
  assert.match(text, /From the broker to a cause on the board/);
  assert.match(text, /Start from the board that matches the job/);
  assert.match(text, /The twin can read the line/);
  assert.match(text, /Find the cause on your line/);
  assert.match(text, /A knowledge twin that matches asset logs and asks before it acts/);
});

test("hero image alt and path are fixed", () => {
  assert.equal(heroImage.src, "/landing/knowledge-twin-board.png");
  assert.equal(
    heroImage.alt,
    "Knowledge twin board: Press 2 stopped, an OPC UA tag matched to an MQTT message, root cause 14 minutes before the stop.",
  );
});

test("sample pills use rose only for Stopped", () => {
  assert.deepEqual(features.cards[0].stats?.map((s) => [s.label, s.value, s.delta, s.tone]), [
    ["Alarm", "Press 2", "Stopped", "rose"],
    ["Matched", "2 logs", "same minute", "muted"],
    ["Cause", "14 min", "before the stop", "muted"],
  ]);
});

test("strip, steps, templates, and safety match the spec", () => {
  assert.equal(sourceStrip.id, "connections");
  assert.deepEqual(sourceStrip.sources, ["OPC UA", "MQTT", "PLCs", "Historians", "CMMS"]);
  assert.deepEqual(steps.map((s) => s.title), ["Connect the line", "Match the logs", "Pin it, then approve"]);
  assert.deepEqual(templates.cards.map((c) => c.title), ["Line health", "Maintenance", "Quality"]);
  assert.equal(templates.blank, "Or start blank and let the twin suggest what to watch.");
  assert.equal(safety.items.length, 4);
  assert.equal(hero.highlight, "cause");
});

test("the systems answer counts connected apps and still names Gmail and Slack", () => {
  const last = landingFaqs(26).at(-1);
  assert.equal(last?.q, "Which systems does it connect to?");
  assert.match(last?.a ?? "", /26 connected apps/);
  assert.match(last?.a ?? "", /Gmail, Slack/);
  assert.match(last?.a ?? "", /OPC UA, MQTT, PLCs, historians, and a CMMS/);
});
