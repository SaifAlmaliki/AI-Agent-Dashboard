import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { GRID_COLS, MAX_H, MIN_H, MIN_W, sizeForBox, type WidgetBox } from "./layout.ts";
import type { WidgetSize } from "./spec.ts";

// The Python port (services/rca-service/src/rca/domains/widgets/layout.py) runs the same file.
const vectors = JSON.parse(readFileSync("services/rca-service/tests/fixtures/layout_vectors.json", "utf8")) as {
  box: Pick<WidgetBox, "w" | "h">;
  expected: WidgetSize;
}[];

test("the vectors cover every box the grid can draw", () => {
  assert.equal(vectors.length, (GRID_COLS - MIN_W + 1) * (MAX_H - MIN_H + 1));
});

test("every vector matches sizeForBox", () => {
  for (const { box, expected } of vectors) {
    assert.equal(sizeForBox(box), expected, `sizeForBox ${JSON.stringify(box)}`);
  }
});
