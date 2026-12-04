import { randomBytes } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

// Reads and updates the app's .env.local during first-run setup (development only).
// Existing lines, comments and unrelated keys are kept; only the given keys change.

export const ENV_FILE = ".env.local";
const envPath = () => path.join(process.cwd(), ENV_FILE);

/** Parses dotenv text into key/value pairs (quotes removed). */
export function parseDotenv(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const match = /^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/.exec(line);
    if (!match) continue;
    let value = match[2].trim();
    const quote = value[0];
    if ((quote === '"' || quote === "'") && value.endsWith(quote) && value.length >= 2) {
      value = value.slice(1, -1);
      if (quote === '"') value = value.replace(/\\n/g, "\n").replace(/\\"/g, '"');
    } else {
      value = value.replace(/\s+#.*$/, "");
    }
    out[match[1]] = value;
  }
  return out;
}

function formatValue(value: string) {
  if (/^[A-Za-z0-9_./:@+\-=,?&%~]*$/.test(value)) return value;
  return `"${value.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, "\\n")}"`;
}

async function readEnvText() {
  try {
    return await readFile(envPath(), "utf8");
  } catch {
    return "";
  }
}

export async function readEnvLocal() {
  return parseDotenv(await readEnvText());
}

/**
 * Sets keys in .env.local. Lines for keys already there are replaced in place;
 * new keys are appended under `section`. Empty strings are skipped, so a blank
 * form field never wipes a saved value.
 */
export async function updateEnvLocal(values: Record<string, string>, section: string) {
  const entries = Object.entries(values).filter(([, v]) => v !== "");
  if (!entries.length) return [];

  const lines = (await readEnvText()).split(/\r?\n/);
  const pending = new Map(entries);
  const updated = lines.map((line) => {
    const key = /^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=/.exec(line)?.[1];
    if (key && pending.has(key)) {
      const value = pending.get(key)!;
      pending.delete(key);
      return `${key}=${formatValue(value)}`;
    }
    return line;
  });

  while (updated.length && updated[updated.length - 1].trim() === "") updated.pop();
  if (pending.size) {
    if (updated.length) updated.push("");
    updated.push(`# ${section}`);
    for (const [key, value] of pending) updated.push(`${key}=${formatValue(value)}`);
  }

  await writeFile(envPath(), `${updated.join("\n")}\n`, { mode: 0o600 });
  // Next reloads env files in dev, but set them now so this process sees them at once.
  for (const [key, value] of entries) process.env[key] = value;
  return entries.map(([key]) => key);
}

/** AGENT_SECRETS_KEY, NEXT_PUBLIC_APP_URL and the default OpenRouter model, if not set yet. */
export function generatedDefaults(origin: string): Record<string, string> {
  const out: Record<string, string> = {};
  if (!process.env.AGENT_SECRETS_KEY) out.AGENT_SECRETS_KEY = randomBytes(32).toString("base64");
  if (!process.env.NEXT_PUBLIC_APP_URL) out.NEXT_PUBLIC_APP_URL = origin;
  if (!process.env.OPENROUTER_MODEL) out.OPENROUTER_MODEL = "anthropic/claude-sonnet-5.5";
  return out;
}
