import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DASHBOARD_NAME_MAX } from "../dashboard-options.ts";

const spec = JSON.parse(readFileSync("services/rca-service/openapi.json", "utf8"));

test("form limits match the API maxLength", () => {
  assert.equal(spec.components.schemas.CreateDashboardIn.properties.name.maxLength, DASHBOARD_NAME_MAX);
});
