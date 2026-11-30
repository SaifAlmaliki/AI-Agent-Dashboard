import { headers } from "next/headers";

// What first-run setup needs to know. Never holds secret values, only whether each one is set.

/** The CloudHike values the app can't start without (database + sign-in). */
const CORE_KEYS = ["DATABASE_URL", "AUTH_URL", "AUTH_PUBLISHABLE_KEY", "AUTH_SECRET_KEY"] as const;

export const API_KEY_FIELDS = [
  "OPENAI_API_KEY",
  "ANTHROPIC_API_KEY",
  "BROWSERBASE_API_KEY",
  "COMPOSIO_API_KEY",
  "JOBS_TARGET_URL",
] as const;
export type ApiKeyField = (typeof API_KEY_FIELDS)[number];

/** True once the database and Auth are configured, so the app itself can run. */
export function isAppConfigured() {
  return CORE_KEYS.every((key) => Boolean(process.env[key]));
}

export type SetupStatus = {
  backend: { database: boolean; auth: boolean; jobs: boolean };
  keys: Record<ApiKeyField | "AGENT_SECRETS_KEY", boolean>;
  aiProvider: "openai" | "anthropic";
  connectAvailable: boolean;
  connected: boolean;
};

export function readSetupStatus(connected: boolean, connectAvailable: boolean): SetupStatus {
  const has = (key: string) => Boolean(process.env[key]);
  return {
    backend: {
      database: has("DATABASE_URL"),
      auth: has("AUTH_URL") && has("AUTH_PUBLISHABLE_KEY") && has("AUTH_SECRET_KEY"),
      jobs: has("JOBS_API_URL") && has("JOBS_API_KEY"),
    },
    keys: {
      OPENAI_API_KEY: has("OPENAI_API_KEY"),
      ANTHROPIC_API_KEY: has("ANTHROPIC_API_KEY"),
      BROWSERBASE_API_KEY: has("BROWSERBASE_API_KEY"),
      COMPOSIO_API_KEY: has("COMPOSIO_API_KEY"),
      JOBS_TARGET_URL: has("JOBS_TARGET_URL"),
      AGENT_SECRETS_KEY: has("AGENT_SECRETS_KEY"),
    },
    aiProvider: process.env.AI_PROVIDER === "anthropic" ? "anthropic" : "openai",
    connectAvailable,
    connected,
  };
}

const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

export function isLoopbackHost(host: string | null) {
  if (!host) return false;
  const name = host.startsWith("[") ? host.slice(0, host.indexOf("]") + 1) : host.split(":")[0];
  return LOOPBACK.has(name.toLowerCase());
}

/**
 * Setup writes .env.local, so it only runs on the developer's own machine:
 * `next dev`, opened at localhost.
 */
export async function canRunSetup() {
  if (process.env.NODE_ENV === "production") return false;
  return isLoopbackHost((await headers()).get("host"));
}

export async function requestOrigin() {
  const h = await headers();
  const host = h.get("host") ?? "localhost:3000";
  const proto = h.get("x-forwarded-proto") ?? "http";
  return `${proto}://${host}`;
}
