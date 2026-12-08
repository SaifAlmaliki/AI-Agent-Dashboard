import assert from "node:assert/strict";
import { test } from "node:test";
import { firstParam } from "./search-params.ts";

test("firstParam takes the first value of a repeated parameter", () => {
  assert.equal(firstParam("a"), "a");
  assert.equal(firstParam(["a", "b"]), "a");
  assert.equal(firstParam([]), undefined);
  assert.equal(firstParam(undefined), undefined);
});
