// Server-only: the schedule endpoints of rca-api. Import from Server Components, route handlers and the agent runtime.
import { api, ApiError, asBadRequest, expectOk, type ApiAuth, type ApiResult } from "./client.ts";
import type { components } from "./types.ts";
import type { SchedulePermissions } from "../schedules/permissions.ts";
import type { ScheduleRule, SchedulingView } from "../schedules/rule.ts";

type Schemas = components["schemas"];

/** A schedule in any status; the stored JSON (`rule`, `permissions`) is typed as the web app's models. */
export type Schedule = Omit<Schemas["ScheduleOut"], "rule" | "permissions"> & { rule: ScheduleRule; permissions: SchedulePermissions };
/** What the schedule form sends. */
export type ScheduleEdits = { title: string; brief: string; rule: ScheduleRule; timezone: string; useBrowser: boolean; widgetId: string | null; permissions: SchedulePermissions };
export type ScheduleProposalInput = Omit<Schemas["ProposeScheduleIn"], "rule" | "permissions"> & { rule: ScheduleRule; permissions?: SchedulePermissions };
export type ScheduleAnswer = { answer: "decline" } | { answer: "confirm"; schedule: ScheduleEdits };
export type ScheduleChange = { enabled: boolean } | ScheduleEdits;

export const MISSING_SCHEDULE = "This schedule no longer exists.";
export const INVALID_SCHEDULE_DETAILS = "Please check the schedule's details.";

const asSchedule = (schedule: Schemas["ScheduleOut"]) => schedule as unknown as Schedule;

/**
 * Saves a schedule for the user to confirm on a chat card; nothing runs until they do. The answer carries rca-api's own
 * failures: 409 `limit_reached` (the agent has the most scheduled tasks it can have), 400 `bad_schedule` and `no_widget`,
 * and 404 for a schedule it should replace that isn't there.
 */
export async function proposeSchedule(auth: ApiAuth, agentId: string, proposal: ScheduleProposalInput): Promise<ApiResult<{ id: string }>> {
  return api(auth, "post", "/v1/agents/{id}/schedule-proposals", { params: { id: agentId }, body: proposal });
}

/** One schedule in any status; a malformed, foreign or missing id is `undefined`. Throws an ApiError when rca-api can't answer. */
export async function getSchedule(auth: ApiAuth, id: string): Promise<Schedule | undefined> {
  const result = await api(auth, "get", "/v1/schedules/{id}", { params: { id } });
  if (result.ok) return asSchedule(result.data);
  if (result.status === 404) return undefined;
  throw new ApiError(result);
}

/** The agent's active schedules (paused ones too), newest first. A pure read. Throws an ApiError when rca-api can't answer. */
export async function listActiveSchedules(auth: ApiAuth, agentId: string): Promise<Schedule[]> {
  return expectOk(await api(auth, "get", "/v1/agents/{id}/schedules", { params: { id: agentId }, query: { status: "active" } })).map(asSchedule);
}

/** What the panel's Scheduling section shows. A pure read. Throws an ApiError when rca-api can't answer. */
export async function getSchedulingView(auth: ApiAuth, agentId: string, runs: number): Promise<SchedulingView> {
  return expectOk(await api(auth, "get", "/v1/agents/{id}/scheduling", { params: { id: agentId }, query: { runs } })) as unknown as SchedulingView;
}

/**
 * The user answered a schedule card. Confirming makes it a schedule (and removes the one it replaces) and gives the first
 * run time; of two confirms exactly one wins and the other is 409. Declining gives `{ declined: true }`.
 */
export async function answerSchedule(auth: ApiAuth, id: string, answer: ScheduleAnswer): Promise<ApiResult<{ schedule: Schedule; nextRunAt: string | null } | { declined: true }>> {
  const result = asBadRequest(await api(auth, "post", "/v1/schedules/{id}/confirm", { params: { id }, body: answer }), INVALID_SCHEDULE_DETAILS);
  if (!result.ok) return result;
  const data = result.data;
  return { ok: true, data: "declined" in data ? { declined: true } : { schedule: asSchedule(data.schedule), nextRunAt: data.nextRunAt } };
}

/** Pauses or resumes (`{ enabled }`) or edits a confirmed schedule. 409: it has finished, or its time passed while it was paused. */
export async function changeSchedule(auth: ApiAuth, id: string, change: ScheduleChange): Promise<ApiResult<Schedule>> {
  const result = asBadRequest(await api(auth, "patch", "/v1/schedules/{id}", { params: { id }, body: change }), INVALID_SCHEDULE_DETAILS);
  return result.ok ? { ok: true, data: asSchedule(result.data) } : result;
}

/** The Run now button: queues a run for rca-jobs to hand to the web app, whether or not the schedule is paused. `queued` is false when a run is already going. */
export const runSchedule = (auth: ApiAuth, id: string) => api(auth, "post", "/v1/schedules/{id}/run", { params: { id } });

/** Deletes a confirmed schedule; its past runs stay in the history. */
export const deleteSchedule = (auth: ApiAuth, id: string) => api(auth, "delete", "/v1/schedules/{id}", { params: { id } });

const isObject = (raw: unknown): raw is Record<string, unknown> => typeof raw === "object" && raw !== null && !Array.isArray(raw);

/** The answer out of a confirm body, or null when it isn't an object. rca-api checks what's inside. */
export const answerFromBody = (raw: unknown): ScheduleAnswer | null => (isObject(raw) ? (raw as ScheduleAnswer) : null);

/** The change out of a PATCH body, or null when it isn't an object. rca-api checks what's inside. */
export const changeFromBody = (raw: unknown): ScheduleChange | null => (isObject(raw) ? (raw as ScheduleChange) : null);
