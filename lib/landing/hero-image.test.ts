import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { heroImage } from "./copy.ts";

test("knowledge-twin hero image is a png in public/landing", () => {
  assert.equal(heroImage.src, "/landing/knowledge-twin-board.png");
  const buf = readFileSync(new URL("../../public/landing/knowledge-twin-board.png", import.meta.url));
  assert.equal(buf.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  assert.ok(buf.length > 10_000);
});
