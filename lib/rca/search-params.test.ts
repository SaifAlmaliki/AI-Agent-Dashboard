import assert from "node:assert/strict";
import { test } from "node:test";
import { firstParam, flagParam, searchHref } from "./search-params.ts";

test("firstParam takes the first value of a repeated parameter", () => {
  assert.equal(firstParam("a"), "a");
  assert.equal(firstParam(["a", "b"]), "a");
  assert.equal(firstParam([]), undefined);
  assert.equal(firstParam(undefined), undefined);
});

test("flagParam is true for 1 and true only", () => {
  assert.equal(flagParam("1"), true);
  assert.equal(flagParam("true"), true);
  assert.equal(flagParam(["1", "0"]), true);
  assert.equal(flagParam("0"), false);
  assert.equal(flagParam("yes"), false);
  assert.equal(flagParam(undefined), false);
});

test("searchHref sets and removes one param and keeps the others, repeats included", () => {
  const params = { show_ignored: "1", tab: ["a", "b"], empty: undefined };
  assert.equal(searchHref("/p", params, { show_info: "1" }), "/p?show_ignored=1&tab=a&tab=b&show_info=1");
  assert.equal(searchHref("/p", params, { show_ignored: undefined }), "/p?tab=a&tab=b");
  assert.equal(searchHref("/p", params, { tab: "c" }), "/p?show_ignored=1&tab=c");
  assert.equal(searchHref("/p", { show_ignored: "1" }, { show_ignored: undefined }), "/p");
  assert.equal(searchHref("/p", {}, {}), "/p");
});
