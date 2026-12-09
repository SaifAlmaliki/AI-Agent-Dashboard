// Server-only: the agent endpoints of rca-api. Import from Server Components, Server Actions and route handlers.
import { cache } from "react";
import { api, ApiError, expectOk, userMessage, type ApiAuth, type ApiFailure } from "./client.ts";
import type { components } from "./types.ts";

export type Agent = components["schemas"]["AgentOut"];
export type AgentInput = components["schemas"]["CreateAgentIn"];
export type AgentChanges = components["schemas"]["UpdateAgentIn"];
export type AgentDeleted = components["schemas"]["AgentDeleted"];

export const MISSING_AGENT = "This agent no longer exists.";
export const INVALID_SELECTION = "Invalid selection. Please try again.";
export const COULD_NOT_CREATE = "Could not create your agent. Please try again.";
export const COULD_NOT_SAVE = "Could not save your changes. Please try again.";
export const COULD_NOT_DELETE = "Could not delete this agent. Please try again.";

type Failure = Pick<ApiFailure, "status" | "detail">;

/** rca-api's own message for the statuses a form can explain (and the retry text for 503), `fallback` for the rest. 422 is a value the form never offers. */
function formMessage(failure: Failure, explained: number[], fallback: string): string {
  if (failure.status === 503 || explained.includes(failure.status)) return userMessage(failure);
  return failure.status === 422 ? INVALID_SELECTION : fallback;
}

/** What a form shows for a failed create: the name and instructions messages (400), the retry text (503), otherwise one fixed sentence. */
export const createFailureMessage = (failure: Failure) => formMessage(failure, [400], COULD_NOT_CREATE);

/** What the edit forms show for a failed save: the validation messages (400), "no longer exists" (404), the retry text (503), otherwise one fixed sentence. */
export const saveFailureMessage = (failure: Failure) => formMessage(failure, [400, 404], COULD_NOT_SAVE);

/** What the sidebar shows for a failed delete: "no longer exists" (404), the retry text (503), otherwise one fixed sentence. */
export const deleteFailureMessage = (failure: Failure) =>
  failure.status === 404 || failure.status === 503 ? userMessage(failure) : COULD_NOT_DELETE;

/** All of the user's agents, newest first. Deduped per request (`auth` is the request's `getApiAuth()`/`requireApiAuth()`). Throws an ApiError when rca-api can't answer. */
export const getUserAgents = cache(async (auth: ApiAuth) => expectOk(await api(auth, "get", "/v1/agents")));

/**
 * One of the user's agents: the ownership gate of every agent route, one call per request. A malformed or foreign id is
 * `undefined`. Throws an ApiError when rca-api can't answer.
 */
export const getUserAgent = cache(async (auth: ApiAuth, agentId: string): Promise<Agent | undefined> => {
  const result = await api(auth, "get", "/v1/agents/{id}", { params: { id: agentId } });
  if (result.ok) return result.data;
  if (result.status === 404) return undefined;
  throw new ApiError(result);
});

export const createAgent = (auth: ApiAuth, input: AgentInput) => api(auth, "post", "/v1/agents", { body: input });

export const updateAgent = (auth: ApiAuth, id: string, changes: AgentChanges) =>
  api(auth, "patch", "/v1/agents/{id}", { params: { id }, body: changes });

/** Deletes the row and everything that hangs on it; the result says which cloud browser login is left to remove. */
export const deleteAgentRow = (auth: ApiAuth, id: string) => api(auth, "delete", "/v1/agents/{id}", { params: { id } });
