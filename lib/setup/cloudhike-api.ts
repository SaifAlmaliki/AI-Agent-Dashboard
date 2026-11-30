// CloudHike.dev workspace API, used only by first-run setup.
// Docs: https://cloudhike.dev/docs/md/connect and https://cloudhike.dev/workspace-prompt.md
import { cookies } from "next/headers";

const CLOUDHIKE = "https://cloudhike.dev";
const API = `${CLOUDHIKE}/api/v1`;
export const SETUP_TOKEN_COOKIE = "xboard_setup_cloudhike";
export const SETUP_STATE_COOKIE = "xboard_setup_state";

/**
 * "Connect to CloudHike" developer app (CloudHike → Settings → API & apps → Developer apps).
 * Fill these in before sharing the source, with http://localhost:3000/api/setup/cloudhike/callback
 * registered as a callback URL, so people who download it can connect with one click.
 * CLOUDHIKE_CLIENT_ID / CLOUDHIKE_CLIENT_SECRET in the environment override them.
 * Without a client ID, setup falls back to pasting a workspace API key.
 */
const BUNDLED_CONNECT_APP = {
  clientId: "",
  clientSecret: "",
};

export function connectApp() {
  const clientId = process.env.CLOUDHIKE_CLIENT_ID || BUNDLED_CONNECT_APP.clientId;
  const clientSecret = process.env.CLOUDHIKE_CLIENT_SECRET || BUNDLED_CONNECT_APP.clientSecret;
  return clientId && clientSecret ? { clientId, clientSecret } : null;
}

export const callbackUrl = (origin: string) => `${origin}/api/setup/cloudhike/callback`;

export function connectUrl(origin: string, state: string) {
  const app = connectApp();
  if (!app) return null;
  const url = new URL(`${CLOUDHIKE}/connect`);
  url.searchParams.set("client_id", app.clientId);
  url.searchParams.set("redirect_uri", callbackUrl(origin));
  url.searchParams.set("state", state);
  return url.toString();
}

export class CloudHikeError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function readError(res: Response) {
  const text = await res.text().catch(() => "");
  try {
    const body = JSON.parse(text);
    const message = body?.error_description ?? body?.message ?? body?.error;
    if (typeof message === "string") return message;
  } catch {}
  return text.slice(0, 200) || `CloudHike answered ${res.status}.`;
}

export async function exchangeCode(code: string, origin: string) {
  const app = connectApp();
  if (!app) throw new CloudHikeError("Connect to CloudHike isn't configured.", 400);
  const res = await fetch(`${CLOUDHIKE}/api/connect/token`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      code,
      redirect_uri: callbackUrl(origin),
      client_id: app.clientId,
      client_secret: app.clientSecret,
    }),
    cache: "no-store",
  });
  if (!res.ok) throw new CloudHikeError(await readError(res), res.status);
  const body = (await res.json()) as { access_token?: string };
  if (!body.access_token) throw new CloudHikeError("CloudHike didn't return a token.", 502);
  return body.access_token;
}

async function api<T>(token: string, path: string, init: RequestInit = {}, as: "json" | "text" = "json"): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      authorization: `Bearer ${token}`,
      ...(init.body ? { "content-type": "application/json" } : {}),
    },
    cache: "no-store",
  });
  if (res.status === 401) throw new CloudHikeError("CloudHike didn't accept this key or connection. Check it, or connect again.", 401);
  if (!res.ok) throw new CloudHikeError(await readError(res), res.status);
  return (as === "json" ? res.json() : res.text()) as Promise<T>;
}

export type CloudHikeProject = { id: string; name: string; slug?: string };
export type ServiceType = "postgres" | "auth" | "jobs";
export type ServiceState = { type: string; status: string; error?: string | null };

export async function listProjects(token: string) {
  const body = await api<{ projects?: CloudHikeProject[] }>(token, "/projects");
  return body.projects ?? [];
}

export async function createProject(token: string, name: string) {
  const body = await api<{ project: CloudHikeProject }>(token, "/projects", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
  return body.project;
}

export async function deployServices(token: string, projectId: string, types: ServiceType[]) {
  return api<unknown>(token, `/projects/${encodeURIComponent(projectId)}/services`, {
    method: "POST",
    body: JSON.stringify({ types }),
  });
}

export async function getProjectServices(token: string, projectId: string) {
  const body = await api<{ services?: ServiceState[]; project?: { services?: ServiceState[] } }>(
    token,
    `/projects/${encodeURIComponent(projectId)}`,
  );
  return (body.services ?? body.project?.services ?? []).map((s) => ({
    type: s.type,
    status: s.status,
    error: s.error ?? null,
  }));
}

export async function getProjectEnv(token: string, projectId: string) {
  return api<string>(token, `/projects/${encodeURIComponent(projectId)}/env`, {}, "text");
}

export async function getSetupToken() {
  return (await cookies()).get(SETUP_TOKEN_COOKIE)?.value ?? null;
}

export async function setSetupToken(token: string) {
  (await cookies()).set(SETUP_TOKEN_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 2,
  });
}

export async function clearSetupToken() {
  (await cookies()).delete(SETUP_TOKEN_COOKIE);
}
