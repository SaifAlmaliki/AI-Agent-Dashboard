"use server";

import { spawn } from "node:child_process";
import path from "node:path";
import {
  CloudHikeError,
  clearSetupToken,
  connectApp,
  createProject,
  deployServices,
  getProjectEnv,
  getProjectServices,
  getSetupToken,
  listProjects,
  setSetupToken,
  type CloudHikeProject,
  type ServiceState,
  type ServiceType,
} from "@/lib/setup/cloudhike-api";
import { countActiveAdmins, createUser, UserInputError } from "@/lib/auth/users";
import { generatedDefaults, parseDotenv, updateEnvLocal } from "@/lib/setup/env-file";
import { API_KEY_FIELDS, canRunSetup, hasActiveAdmin, readSetupStatus, requestOrigin, type SetupStatus } from "@/lib/setup/status";

type Result<T> = ({ ok: true } & T) | { ok: false; error: string };

const NOT_ALLOWED = "Setup only runs with `npm run dev`, opened at http://localhost.";

async function guard() {
  if (!(await canRunSetup())) throw new CloudHikeError(NOT_ALLOWED, 403);
}

async function token() {
  const t = await getSetupToken();
  if (!t) throw new CloudHikeError("Connect CloudHike.dev first.", 401);
  return t;
}

function fail(error: unknown): { ok: false; error: string } {
  if (error instanceof CloudHikeError) return { ok: false, error: error.message };
  console.error("[setup]", error);
  return { ok: false, error: "Something went wrong. Check the terminal running npm run dev." };
}

export async function getSetupStatusAction(): Promise<Result<{ status: SetupStatus }>> {
  try {
    await guard();
    return {
      ok: true,
      status: readSetupStatus(Boolean(await getSetupToken()), Boolean(connectApp()), await hasActiveAdmin()),
    };
  } catch (error) {
    return fail(error);
  }
}

export async function connectWithApiKeyAction(apiKey: string): Promise<Result<object>> {
  try {
    await guard();
    const key = apiKey.trim();
    if (!/^ic[a-z]*_\S+$/.test(key)) {
      return { ok: false, error: "Paste the workspace API key (it starts with icu_) from CloudHike → Connect MCP." };
    }
    await listProjects(key); // proves the key works
    await setSetupToken(key);
    return { ok: true };
  } catch (error) {
    return fail(error);
  }
}

export async function disconnectCloudhikeAction(): Promise<Result<object>> {
  try {
    await guard();
    await clearSetupToken();
    return { ok: true };
  } catch (error) {
    return fail(error);
  }
}

export async function listProjectsAction(): Promise<Result<{ projects: CloudHikeProject[] }>> {
  try {
    await guard();
    return { ok: true, projects: await listProjects(await token()) };
  } catch (error) {
    if (error instanceof CloudHikeError && error.status === 401) await clearSetupToken();
    return fail(error);
  }
}

export async function createProjectAction(name: string): Promise<Result<{ project: CloudHikeProject }>> {
  try {
    await guard();
    const clean = name.trim();
    if (clean.length < 2 || clean.length > 40) return { ok: false, error: "Use 2 to 40 characters." };
    return { ok: true, project: await createProject(await token(), clean) };
  } catch (error) {
    return fail(error);
  }
}

export async function deployServicesAction(projectId: string, withJobs: boolean): Promise<Result<object>> {
  try {
    await guard();
    const types: ServiceType[] = withJobs ? ["postgres", "jobs"] : ["postgres"];
    await deployServices(await token(), projectId, types);
    return { ok: true };
  } catch (error) {
    return fail(error);
  }
}

export async function projectServicesAction(projectId: string): Promise<Result<{ services: ServiceState[] }>> {
  try {
    await guard();
    return { ok: true, services: await getProjectServices(await token(), projectId) };
  } catch (error) {
    return fail(error);
  }
}

/** Downloads the project's .env and merges it into .env.local. Returns key names only. */
export async function saveCloudhikeEnvAction(projectId: string): Promise<Result<{ written: string[] }>> {
  try {
    await guard();
    const env = parseDotenv(await getProjectEnv(await token(), projectId));
    if (!env.DATABASE_URL) {
      return { ok: false, error: "The project's database isn't ready yet. Try again in a moment." };
    }
    const written = await updateEnvLocal(
      { ...env, ...generatedDefaults(await requestOrigin()) },
      "CloudHike.dev (added by setup)",
    );
    return { ok: true, written };
  } catch (error) {
    return fail(error);
  }
}

const TABLES_FAILED =
  "Couldn't create the tables automatically. On the local Docker stack, run `npm run db:migrate`. " +
  "On hosted Postgres, run `uv run alembic upgrade app@head` in services/rca-service with MIGRATION_DATABASE_URL set to the database's owner URL (it needs uv).";

/** Creates or updates the app tables with Alembic (branch `app` only, which works on plain Postgres and never drops data). */
export async function pushDatabaseAction(): Promise<Result<{ output: string }> | { ok: false; error: string; output: string }> {
  try {
    await guard();
  } catch (error) {
    return fail(error);
  }
  const databaseUrl = process.env.DIRECT_URL || process.env.DATABASE_URL;
  if (!databaseUrl) return { ok: false, error: "DATABASE_URL isn't set yet.", output: "" };

  return new Promise((resolve) => {
    let output = "";
    const child = spawn("uv", ["run", "alembic", "upgrade", "app@head"], {
      cwd: path.join(process.cwd(), "services", "rca-service"),
      env: { ...process.env, MIGRATION_DATABASE_URL: databaseUrl, NO_COLOR: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    });
    const timer = setTimeout(() => child.kill(), 120_000);
    const collect = (chunk: Buffer) => {
      output = (output + chunk.toString()).slice(-4000);
    };
    child.stdout.on("data", collect);
    child.stderr.on("data", collect);
    const finish = (code: number | null) => {
      clearTimeout(timer);
      // eslint-disable-next-line no-control-regex
      const clean = output.replace(/\u001b\[[0-9;]*[A-Za-z]/g, "").trim();
      resolve(
        code === 0
          ? { ok: true, output: clean }
          : { ok: false, error: TABLES_FAILED, output: clean },
      );
    };
    child.on("error", () => finish(1));
    child.on("close", finish);
  });
}

export type ApiKeyInput = Partial<Record<(typeof API_KEY_FIELDS)[number], string>>;

const MODEL_SLUG = /^[A-Za-z0-9][A-Za-z0-9._-]*\/[A-Za-z0-9][A-Za-z0-9._:@+-]*$/;

const KEY_RULES: Record<(typeof API_KEY_FIELDS)[number], (v: string) => string | null> = {
  OPENROUTER_API_KEY: (v) => (v.startsWith("sk-or-") ? null : "An OpenRouter key starts with sk-or-."),
  OPENROUTER_MODEL: (v) => (MODEL_SLUG.test(v) ? null : "Use an OpenRouter model slug, such as anthropic/claude-sonnet-5.5."),
  BROWSERBASE_API_KEY: (v) => (v.startsWith("bb_") ? null : "A Browserbase key starts with bb_."),
  COMPOSIO_API_KEY: (v) => (v.startsWith("ak_") ? null : "Use a Composio project key (ak_…), not a consumer key."),
  JOBS_TARGET_URL: (v) => (/^https:\/\/[^\s/]+/.test(v) ? null : "Use a public https URL, such as a tunnel."),
};

/** Saves the API keys the user filled in. Blank fields keep what's already saved. */
export async function saveApiKeysAction(input: ApiKeyInput): Promise<Result<{ saved: string[] }>> {
  try {
    await guard();
    const values: Record<string, string> = {};
    for (const field of API_KEY_FIELDS) {
      const value = (input[field] ?? "").trim();
      if (!value) continue;
      const problem = KEY_RULES[field](value);
      if (problem) return { ok: false, error: `${field}: ${problem}` };
      values[field] = field === "JOBS_TARGET_URL" ? value.replace(/\/+$/, "") : value;
    }
    const saved = await updateEnvLocal(
      { ...generatedDefaults(await requestOrigin()), ...values },
      "API keys (added by setup)",
    );
    return { ok: true, saved };
  } catch (error) {
    return fail(error);
  }
}

/** Creates the first admin. Accounts are only created by an admin, so this is how a fresh dev copy gets its first account. */
export async function createFirstAdminAction(input: {
  name: string;
  email: string;
  password: string;
}): Promise<Result<object>> {
  try {
    await guard();
    const name = input.name.trim();
    const email = input.email.trim();
    if (!name) return { ok: false, error: "Enter a name." };
    if (!email.includes("@")) return { ok: false, error: "Enter a valid email address." };
    if ((await countActiveAdmins()) > 0) return { ok: false, error: "An admin already exists. Sign in instead." };
    await createUser({ name, email, password: input.password, role: "admin", mustChangePassword: false });
    return { ok: true };
  } catch (error) {
    if (error instanceof UserInputError) return { ok: false, error: error.message };
    return fail(error);
  }
}
