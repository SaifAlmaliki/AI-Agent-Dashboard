import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { heroImage } from "./copy.ts";

test("knowledge-twin hero image is a jpeg in public/landing", () => {
  assert.equal(heroImage.src, "/landing/knowledge-twin-line.jpg");
  const buf = readFileSync(new URL("../../public/landing/knowledge-twin-line.jpg", import.meta.url));
  assert.equal(buf.subarray(0, 3).toString("hex"), "ffd8ff");
  assert.ok(buf.length > 10_000);
});
