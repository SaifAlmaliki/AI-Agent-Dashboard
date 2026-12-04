import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

test("the landing page renders the copy module and drops the sales mock", () => {
  const src = readFileSync(new URL("../../app/page.tsx", import.meta.url), "utf8");
  assert.match(src, /from "@\/lib\/landing\/copy"/);
  assert.match(src, /landingFaqs\(APPS\.length\)/);
  assert.match(src, /features\.cards\.map/);
  assert.match(src, /sourceStrip\.sources/);
  assert.match(src, /heroImage\.src/);
  assert.doesNotMatch(src, /ProductPreview|AppLogo|DASHBOARD_TEMPLATES|MRR|Sales Owl|HubSpot|#apps/);
});
