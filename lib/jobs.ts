import { isIP } from "node:net";

export type JobRun = { id: string; status: "queued" | "running" | "succeeded" | "failed" | "cancelled"; error: string | null };

/**
 * Where CloudHike Jobs should call this app. Jobs refuses private addresses, so background tasks are off
 * under localhost unless JOBS_TARGET_URL points at a tunnel. Chat runs don't need this.
 */
function getPublicAppUrl(): string | undefined {
  const raw = process.env.JOBS_TARGET_URL || process.env.NEXT_PUBLIC_APP_URL;
  if (!raw) return undefined;
  try {
    const { hostname, protocol } = new URL(raw);
    const isLocal = hostname === "localhost" || hostname.endsWith(".local") || isIP(hostname) !== 0;
    return protocol === "https:" && !isLocal ? raw.replace(/\/$/, "") : undefined;
  } catch {
    return undefined;
  }
}

/**
 * Always false: CloudHike Jobs is retired (data-access Task 5 removed the signed /api/jobs routes it called) and
 * background tasks run through rca-jobs now. What still asks is the CloudHike schedule sync, which goes with this file in Task 16.
 */
export const areJobsAvailable = () => false;

function jobsFetch(path: string, init?: RequestInit) {
  return fetch(`${process.env.JOBS_API_URL}${path}`, {
    ...init,
    headers: { "content-type": "application/json", "x-api-key": process.env.JOBS_API_KEY!, ...init?.headers },
    signal: AbortSignal.timeout(15_000),
  });
}

/**
 * Asks Jobs to POST `body` to one of this app's routes. Runs aren't retried, because repeating a browser
 * task could submit a form twice. Throws if Jobs refuses, including when its concurrency limit is reached.
 */
export async function startJobRun({
  path,
  body,
  timeoutSeconds,
}: {
  path: string;
  body: unknown;
  timeoutSeconds: number;
}): Promise<JobRun> {
  const response = await jobsFetch("/runs", {
    method: "POST",
    body: JSON.stringify({
      url: `${getPublicAppUrl()}${path}`,
      method: "POST",
      body,
      timeoutSeconds,
      retries: 0,
      callbackUrl: null,
    }),
  });
  if (!response.ok) throw Object.assign(new Error("Jobs refused the run"), { status: response.status });
  return response.json();
}

export async function getJobRun(id: string): Promise<JobRun | undefined> {
  const response = await jobsFetch(`/runs/${encodeURIComponent(id)}`);
  return response.ok ? response.json() : undefined;
}

/** Calls one of this app's routes on a cron schedule. Jobs skips a time if the last run hasn't finished. Throws if Jobs refuses. */
export async function createJobSchedule({
  name,
  cron,
  timezone,
  path,
  body,
  timeoutSeconds,
  enabled = true,
}: {
  name: string;
  cron: string;
  timezone: string;
  path: string;
  body: unknown;
  timeoutSeconds: number;
  enabled?: boolean;
}): Promise<{ id: string }> {
  const response = await jobsFetch("/schedules", {
    method: "POST",
    body: JSON.stringify({
      name: name.slice(0, 100),
      cron,
      timezone,
      enabled,
      url: `${getPublicAppUrl()}${path}`,
      method: "POST",
      body,
      timeoutSeconds,
      retries: 0,
      callbackUrl: null,
    }),
  });
  if (!response.ok) throw Object.assign(new Error("Jobs refused the schedule"), { status: response.status });
  return response.json();
}

/** Pauses or resumes a schedule. Resuming picks up from its next time, so paused times aren't made up. Throws if Jobs refuses, and a 404 means it's gone. */
export async function setJobScheduleEnabled(id: string, enabled: boolean): Promise<void> {
  const response = await jobsFetch(`/schedules/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ enabled }) });
  if (!response.ok) throw Object.assign(new Error("Jobs refused to change the schedule"), { status: response.status });
}

export async function deleteJobSchedule(id: string): Promise<void> {
  const response = await jobsFetch(`/schedules/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!response.ok && response.status !== 404) throw Object.assign(new Error("Jobs refused to delete the schedule"), { status: response.status });
}
