"use server";

import { revalidatePath } from "next/cache";
import { isAgentAvatarKey } from "@/lib/agent-options";
import { deleteAgent } from "@/lib/agent-delete";
import { guardAction } from "@/lib/api/action";
import {
  INVALID_SELECTION,
  createAgent,
  createFailureMessage,
  deleteFailureMessage,
  saveFailureMessage,
  updateAgent,
  type AgentChanges,
} from "@/lib/api/agents";
import { isColorKey } from "@/lib/dashboard-options";
import { getUserDashboards, setActiveDashboardCookie } from "@/lib/dashboards";
import { requireApiAuth } from "@/lib/session";

const failed = (error: string) => ({ error });

/** Switch the active dashboard. Setting the cookie re-renders the current route. */
export async function selectDashboardAction(dashboardId: string): Promise<{ error?: string }> {
  return guardAction(async () => {
    const owned = (await getUserDashboards(await requireApiAuth())).some((d) => d.id === dashboardId);
    if (owned) await setActiveDashboardCookie(dashboardId);
    return {};
  }, failed);
}

export type CreateAgentInput = {
  name: string;
  avatar: string;
  color: string;
  instructions?: string;
};

/** Save a new agent and re-render the workspace layout so the sidebar lists it in this same response. rca-api checks the name and the instructions and answers with the message to show. */
export async function createAgentAction(
  input: CreateAgentInput,
): Promise<{ id: string; error?: never } | { id?: never; error: string }> {
  return guardAction(async () => {
    const auth = await requireApiAuth();

    const { avatar, color } = input ?? {};
    if (!isAgentAvatarKey(avatar) || !isColorKey(color)) return { error: INVALID_SELECTION };

    // The model isn't chosen per agent: every agent runs on the user's AI connection from Settings.
    const result = await createAgent(auth, {
      name: String(input?.name ?? ""),
      avatar,
      color,
      instructions: String(input?.instructions ?? ""),
    });
    if (!result.ok) return { error: createFailureMessage(result) };

    revalidatePath("/dashboard", "layout");
    return { id: result.data.id };
  }, failed);
}

export type UpdateAgentInput = {
  name?: string;
  avatar?: string;
  /** An empty string clears the instructions. */
  instructions?: string;
};

/** Update the given fields of one of the user's agents, and re-render the layout so the sidebar and header follow. */
export async function updateAgentAction(agentId: string, input: UpdateAgentInput): Promise<{ error?: string }> {
  return guardAction(async () => {
    const auth = await requireApiAuth();
    const changes: AgentChanges = {};

    if (input?.name !== undefined) changes.name = String(input.name);
    if (input?.avatar !== undefined) {
      if (!isAgentAvatarKey(input.avatar)) return { error: INVALID_SELECTION };
      changes.avatar = input.avatar;
    }
    if (input?.instructions !== undefined) changes.instructions = String(input.instructions);
    if (Object.keys(changes).length === 0) return {};

    const result = await updateAgent(auth, agentId, changes);
    if (!result.ok) return { error: saveFailureMessage(result) };

    revalidatePath("/dashboard", "layout");
    return {};
  }, failed);
}

/** Removes one of the user's agents and everything that belongs to it. Usage rows stay. */
export async function deleteAgentAction(agentId: string): Promise<{ error?: string }> {
  return guardAction(async () => {
    const auth = await requireApiAuth();

    const result = await deleteAgent(auth, agentId);
    if (!result.ok) return { error: deleteFailureMessage(result) };

    revalidatePath("/dashboard", "layout");
    return {};
  }, failed);
}
