/**
 * Builds layout_vectors.json from lib/widgets/layout.ts, the TypeScript `sizeForBox` as it behaves today.
 * The Python port (src/rca/domains/widgets/layout.py) and lib/widgets/layout.test.ts both run these rows.
 * Regenerate from the repo root:
 * `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON services/rca-service/tests/fixtures/make_layout_vectors.ts`
 */
import { writeFileSync } from "node:fs";
import { GRID_COLS, MAX_H, MIN_H, MIN_W, sizeForBox } from "../../../../lib/widgets/layout.ts";

const OUTPUT = new URL("./layout_vectors.json", import.meta.url);

// Every box size the grid can draw
const rows = [];
for (let w = MIN_W; w <= GRID_COLS; w++) {
  for (let h = MIN_H; h <= MAX_H; h++) rows.push({ box: { w, h }, expected: sizeForBox({ w, h }) });
}

writeFileSync(OUTPUT, `[\n${rows.map((row) => `  ${JSON.stringify(row)}`).join(",\n")}\n]\n`, "utf8");
console.log(`size_for_box: ${rows.length}`);
