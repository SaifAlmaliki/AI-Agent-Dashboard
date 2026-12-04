// Creates the first admin (or promotes an existing account). Run with `npm run create-admin`.
// Plain Node: relative .ts imports only, no `@/` aliases.
import { createInterface } from "node:readline/promises";
import { parseArgs } from "node:util";
import { eq } from "drizzle-orm";
import { drizzle } from "drizzle-orm/postgres-js";
import postgres from "postgres";
import * as schema from "../db/schema.ts";
import { generatePassword, hashPassword, passwordProblem } from "../lib/auth/password.ts";
import { normalizeEmail } from "../lib/auth/policy.ts";

for (const file of [".env.local", ".env"]) {
  try {
    process.loadEnvFile(file);
  } catch {
    // file missing: fine
  }
}

class Fatal extends Error {}

function die(message: string): never {
  throw new Fatal(message);
}

const url = process.env.DATABASE_URL || process.env.DIRECT_URL;
if (!url) {
  console.error("DATABASE_URL isn't set.");
  process.exit(1);
}

let values: { name?: string; email?: string; password?: string };
try {
  ({ values } = parseArgs({
    options: {
      name: { type: "string" },
      email: { type: "string" },
      password: { type: "string" },
    },
    strict: true,
  }));
} catch (err) {
  console.error(err instanceof Error ? err.message : err);
  console.error('Usage: npm run create-admin -- --name "Jane" --email jane@example.com [--password "..."]');
  process.exit(1);
}

let rl: ReturnType<typeof createInterface> | undefined;
let closed = false;

async function ask(question: string): Promise<string> {
  if (!rl) {
    rl = createInterface({ input: process.stdin, output: process.stdout });
    rl.once("close", () => {
      closed = true;
    });
  }
  const current = rl;
  const answer = await Promise.race([
    current.question(question),
    new Promise<null>((resolve) => current.once("close", () => resolve(null))),
  ]);
  if (answer === null || closed) {
    die("\nNo input available. Pass --name, --email and --password as flags.");
  }
  return answer.trim();
}

const client = postgres(url, { prepare: false });
const db = drizzle({ client, schema });

async function main() {
  const name = (values.name ?? (await ask("Name: "))).trim();
  const rawEmail = values.email ?? (await ask("Email: "));
  if (!name) die("Name can't be empty.");
  const email = normalizeEmail(rawEmail);
  if (!email || !email.includes("@")) die("Enter a valid email address.");

  const generated = values.password === undefined;
  const password = values.password ?? generatePassword();
  const problem = passwordProblem(password);
  if (problem) die(problem);

  const [existing] = await db
    .select({ id: schema.users.id })
    .from(schema.users)
    .where(eq(schema.users.email, email))
    .limit(1);

  if (existing) {
    const answer = await ask("Promote this account to admin, set this password, re-enable it and sign it out everywhere? (y/N) ");
    if (answer.toLowerCase() !== "y") {
      console.log("Nothing changed.");
      return;
    }
    await db
      .update(schema.users)
      .set({
        role: "admin",
        passwordHash: await hashPassword(password),
        mustChangePassword: false,
        disabledAt: null,
        failedSignIns: 0,
        lockedUntil: null,
        updatedAt: new Date(),
      })
      .where(eq(schema.users.id, existing.id));
    await db.delete(schema.sessions).where(eq(schema.sessions.userId, existing.id));
  } else {
    await db.insert(schema.users).values({
      name,
      email,
      passwordHash: await hashPassword(password),
      role: "admin",
      mustChangePassword: false,
    });
  }

  console.log(`Admin ready: ${email}`);
  if (generated) {
    console.log(`Password: ${password}`);
    console.log("Store this password somewhere safe. It won't be shown again.");
  }
}

let code = 0;
try {
  await main();
} catch (err) {
  console.error(err instanceof Fatal ? err.message : err);
  code = 1;
} finally {
  rl?.close();
  await client.end();
}
process.exit(code);
