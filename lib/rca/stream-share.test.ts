import assert from "node:assert/strict";
import { test } from "node:test";
import { createStreamShare } from "./stream-share.ts";

function fakeSocket() {
  const log: string[] = [];
  const share = createStreamShare(() => {
    log.push("open");
    return () => log.push("close");
  });
  return { share, log };
}

test("two subscribers share one socket", () => {
  const { share, log } = fakeSocket();
  const first = share.acquire();
  const second = share.acquire();
  assert.deepEqual(log, ["open"]);
  assert.equal(share.subscribers(), 2);
  first();
  second();
});

test("the socket closes when the last subscriber leaves", () => {
  const { share, log } = fakeSocket();
  const first = share.acquire();
  const second = share.acquire();
  first();
  assert.deepEqual(log, ["open"], "one is still listening");
  second();
  assert.deepEqual(log, ["open", "close"]);
  assert.equal(share.subscribers(), 0);
});

test("a subscriber that leaves twice counts once, and a later subscriber opens a new socket", () => {
  const { share, log } = fakeSocket();
  const first = share.acquire();
  const second = share.acquire();
  first();
  first();
  assert.equal(share.subscribers(), 1);
  assert.deepEqual(log, ["open"]);
  second();
  const third = share.acquire();
  assert.deepEqual(log, ["open", "close", "open"]);
  third();
  assert.deepEqual(log, ["open", "close", "open", "close"]);
});

test("a strict-mode remount (acquire, release, acquire) ends with one open socket", () => {
  const { share, log } = fakeSocket();
  share.acquire()();
  const again = share.acquire();
  assert.deepEqual(log, ["open", "close", "open"]);
  assert.equal(share.subscribers(), 1);
  again();
});
