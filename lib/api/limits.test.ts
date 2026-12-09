import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { AGENT_INSTRUCTIONS_MAX, AGENT_NAME_MAX } from "../agent-options.ts";
import { DASHBOARD_NAME_MAX } from "../dashboard-options.ts";

const spec = JSON.parse(readFileSync("services/rca-service/openapi.json", "utf8"));
const schemas = spec.components.schemas;
const maxLength = (property: { maxLength?: number; anyOf?: { maxLength?: number }[] }) =>
  property.maxLength ?? property.anyOf?.find((variant) => variant.maxLength !== undefined)?.maxLength;

test("form limits match the API maxLength", () => {
  assert.equal(schemas.CreateDashboardIn.properties.name.maxLength, DASHBOARD_NAME_MAX);
  for (const body of [schemas.CreateAgentIn, schemas.UpdateAgentIn]) {
    assert.equal(maxLength(body.properties.name), AGENT_NAME_MAX);
    assert.equal(maxLength(body.properties.instructions), AGENT_INSTRUCTIONS_MAX);
  }
});
