import { headers } from "next/headers";
import { countActiveAdmins } from "@/lib/auth/users";

// What first-run setup needs to know. Never holds secret values, only whether each one is set.

/** The values the app can't start without. */
const CORE_KEYS = ["DATABASE_URL"] as const;

export const API_KEY_FIELDS = [
  "OPENROUTER_API_KEY",
  "OPENROUTER_MODEL",
  "BROWSERBASE_API_KEY",
  "COMPOSIO_API_KEY",
  "JOBS_TARGET_URL",
] as const;
export type ApiKeyField = (typeof API_KEY_FIELDS)[number];

/** True once the database is configured, so the app itself can run. */
export function isAppConfigured() {
  return CORE_KEYS.every((key) => Boolean(process.env[key]));
}

export type SetupStatus = {
  backend: { database: boolean; jobs: boolean };
  keys: Record<ApiKeyField | "AGENT_SECRETS_KEY", boolean>;
  connectAvailable: boolean;
  connected: boolean;
  hasAdmin: boolean;
};

export function readSetupStatus(connected: boolean, connectAvailable: boolean, hasAdmin: boolean): SetupStatus {
  const has = (key: string) => Boolean(process.env[key]);
  return {
    backend: {
      database: has("DATABASE_URL"),
      jobs: has("JOBS_API_URL") && has("JOBS_API_KEY"),
    },
    keys: {
      OPENROUTER_API_KEY: has("OPENROUTER_API_KEY"),
      OPENROUTER_MODEL: has("OPENROUTER_MODEL"),
      BROWSERBASE_API_KEY: has("BROWSERBASE_API_KEY"),
      COMPOSIO_API_KEY: has("COMPOSIO_API_KEY"),
      JOBS_TARGET_URL: has("JOBS_TARGET_URL"),
      AGENT_SECRETS_KEY: has("AGENT_SECRETS_KEY"),
    },
    connectAvailable,
    connected,
    hasAdmin,
  };
}

/** False when the database is missing or has no tables yet, which is normal during setup. */
export async function hasActiveAdmin() {
  try {
    return (await countActiveAdmins()) > 0;
  } catch {
    return false;
  }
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
