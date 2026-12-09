import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

// Next.js has no database access: only rca-api talks to Postgres. The patterns are built from pieces so this
// file can't match itself.
const DRIVER = ["drizzle", "-orm"].join("");
const KIT = ["drizzle", "-kit"].join("");
const POSTGRES = ["post", "gres"].join("");
const APP_DB = ["@/", "db"].join("");
const ENV_NAMES = [["DATABASE", "_URL"].join(""), ["DIRECT", "_URL"].join("")];
const ENV_NAME = new RegExp(ENV_NAMES.join("|"));
// import x from "m", import "m", import("m"), export … from "m", require("m"), with or without a subpath.
const SPECIFIER = `(?:from|import|require)\\s*\\(?\\s*["']`;
const FORBIDDEN = new RegExp(
  [
    `${SPECIFIER}(?:${DRIVER}|${KIT}|${POSTGRES})(?:/[^"']*)?["']`,
    `${SPECIFIER}${APP_DB}(?:/[^"']*)?["']`,
    ENV_NAME.source,
  ].join("|"),
);

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const SELF = fileURLToPath(import.meta.url);
const SOURCE_FILE = /\.(?:ts|tsx|mts|cts|js|jsx|mjs|cjs)$/;
const SOURCE_DIRS = ["app", "lib", "components", "hooks", "scripts"];
const TEXT_FILES = [".env.example", "infra/env/web.env.example", "Dockerfile.web"];

function sourceFiles(path: string): string[] {
  if (!existsSync(path)) return [];
  return readdirSync(path, { withFileTypes: true }).flatMap((entry) => {
    const full = join(path, entry.name);
    if (entry.isDirectory()) return entry.name === "node_modules" ? [] : sourceFiles(full);
    return SOURCE_FILE.test(entry.name) && full !== SELF ? [full] : [];
  });
}

// proxy.ts, next.config.ts, instrumentation.ts, postcss.config.mjs and any other config file in the root.
function rootSourceFiles(): string[] {
  return readdirSync(ROOT, { withFileTypes: true })
    .filter((entry) => entry.isFile() && SOURCE_FILE.test(entry.name))
    .map((entry) => join(ROOT, entry.name));
}

const relative = (file: string) => file.slice(ROOT.length);

test("no Next.js source touches the database", () => {
  const files = [...SOURCE_DIRS.flatMap((dir) => sourceFiles(join(ROOT, dir))), ...rootSourceFiles()];
  assert.ok(files.length > 50, `the walk should find the app's source files, found ${files.length}`);
  const offenders = files.filter((file) => FORBIDDEN.test(readFileSync(file, "utf8"))).map(relative);
  assert.deepEqual(offenders, [], "these files import a database driver, import @/db or read a database URL variable");
});

test("env templates and the web image have no database URL", () => {
  const files = TEXT_FILES.map((name) => join(ROOT, name));
  for (const file of files) assert.ok(existsSync(file), `${relative(file)} should exist (the check must not pass by skipping it)`);
  const offenders = files.filter((file) => ENV_NAME.test(readFileSync(file, "utf8"))).map(relative);
  assert.deepEqual(offenders, [], "the web app has no database URL: remove it from these files");
});

test("package.json and the lock file have no database driver", () => {
  const banned = [DRIVER, KIT, POSTGRES];
  const pkg = JSON.parse(readFileSync(join(ROOT, "package.json"), "utf8"));
  const declared = ["dependencies", "devDependencies", "optionalDependencies", "peerDependencies"].flatMap((field) =>
    Object.keys(pkg[field] ?? {}).map((name) => `${field}.${name}`),
  );
  assert.deepEqual(
    declared.filter((entry) => banned.includes(entry.slice(entry.indexOf(".") + 1))),
    [],
    "package.json must not list a database driver",
  );
  const lock = JSON.parse(readFileSync(join(ROOT, "package-lock.json"), "utf8"));
  const locked = Object.keys(lock.packages ?? {}).filter((path) => banned.some((name) => path.endsWith(`node_modules/${name}`)));
  assert.deepEqual(locked, [], "package-lock.json must not contain a database driver (run npm install)");
});

test("there is no db/ directory", () => {
  assert.equal(existsSync(join(ROOT, "db")), false, "db/ must not exist: the tables are defined in services/rca-service");
});
