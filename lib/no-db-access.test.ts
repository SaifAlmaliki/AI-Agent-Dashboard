import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

// Next.js has no database access: only rca-api talks to Postgres. The pattern is built from pieces so this
// file can't match itself.
const DRIVER = ["drizzle", "-orm"].join("");
const POSTGRES = ["post", "gres"].join("");
const APP_DB = ["@/", "db"].join("");
const ENV_NAMES = [["DATABASE", "_URL"].join(""), ["DIRECT", "_URL"].join("")];
const FORBIDDEN = new RegExp(
  [
    `from\\s+["']${DRIVER}[^"']*["']`,
    `from\\s+["']${POSTGRES}["']`,
    `require\\(\\s*["'](?:${DRIVER}[^"']*|${POSTGRES})["']\\s*\\)`,
    `["']${APP_DB}(?:/[^"']*)?["']`,
    ...ENV_NAMES,
  ].join("|"),
);

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const SELF = fileURLToPath(import.meta.url);
const SOURCE_FILE = /\.(?:ts|tsx|mjs|js)$/;

function sourceFiles(path: string): string[] {
  if (!existsSync(path)) return [];
  const entries = readdirSync(path, { withFileTypes: true });
  return entries.flatMap((entry) => {
    const full = join(path, entry.name);
    if (entry.isDirectory()) return entry.name === "node_modules" ? [] : sourceFiles(full);
    return SOURCE_FILE.test(entry.name) && full !== SELF ? [full] : [];
  });
}

test("no Next.js source touches the database", () => {
  const roots = ["app", "lib", "components", "hooks", "scripts"].map((dir) => join(ROOT, dir));
  const files = [
    ...roots.flatMap(sourceFiles),
    ...["proxy.ts", "next.config.ts", "instrumentation.ts"].map((name) => join(ROOT, name)).filter(existsSync),
  ];
  assert.ok(files.length > 50, "the walk should find the app's source files");
  const offenders = files.filter((file) => FORBIDDEN.test(readFileSync(file, "utf8")));
  assert.deepEqual(offenders.map((file) => file.slice(ROOT.length)), []);
});

test("package.json has no database driver", () => {
  const pkg = JSON.parse(readFileSync(join(ROOT, "package.json"), "utf8"));
  const names = Object.keys({ ...pkg.dependencies, ...pkg.devDependencies });
  assert.ok(!names.includes(DRIVER));
  assert.ok(!names.includes(POSTGRES));
  assert.ok(!names.includes("drizzle-kit"));
});

test("there is no db/ directory", () => {
  assert.equal(existsSync(join(ROOT, "db")), false);
});
