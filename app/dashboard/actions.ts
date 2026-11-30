"use server";

import { and, eq } from "drizzle-orm";
import { revalidatePath } from "next/cache";
import { agents, db } from "@/db";
import { AGENT_INSTRUCTIONS_MAX, AGENT_NAME_MAX, isAgentAvatarKey } from "@/lib/agent-options";
import { deleteOwnedAgent } from "@/lib/agents-delete";
import { getUserAgent } from "@/lib/agents";
import { isColorKey } from "@/lib/dashboard-options";
import { getUserDashboards, setActiveDashboardCookie } from "@/lib/dashboards";
import { agentLimitError } from "@/lib/plan-limits";
import { requireUser } from "@/lib/session";

/** Switch the active dashboard. Setting the cookie re-renders the current route. */
export async function selectDashboardAction(dashboardId: string) {
  const user = await requireUser();
  const owned = (await getUserDashboards(user.id)).some((d) => d.id === dashboardId);
  if (owned) await setActiveDashboardCookie(dashboardId);
}

export type CreateAgentInput = {
  name: string;
  avatar: string;
  color: string;
  instructions?: string;
};

/** Save a new agent and re-render the workspace layout so the sidebar lists it in this same response. */
export async function createAgentAction(
  input: CreateAgentInput,
): Promise<{ id: string; error?: never } | { id?: never; error: string }> {
  const user = await requireUser();

  const name = String(input?.name ?? "").trim();
  const instructions = String(input?.instructions ?? "").trim();
  const { avatar, color } = input ?? {};
  if (!name) return { error: "Please give your agent a name." };
  if (name.length > AGENT_NAME_MAX) return { error: `Name must be ${AGENT_NAME_MAX} characters or fewer.` };
  if (instructions.length > AGENT_INSTRUCTIONS_MAX)
    return { error: `Instructions must be ${AGENT_INSTRUCTIONS_MAX} characters or fewer.` };
  if (!isAgentAvatarKey(avatar) || !isColorKey(color)) return { error: "Invalid selection. Please try again." };

  const limit = await agentLimitError(user.id);
  if (limit) return { error: limit };

  try {
    // The model isn't chosen per agent: every agent runs on the user's AI connection from Settings.
    const [{ id }] = await db
      .insert(agents)
      .values({ userId: user.id, name, avatar, color, instructions: instructions || null })
      .returning({ id: agents.id });
    revalidatePath("/dashboard", "layout");
    return { id };
  } catch (err) {
    console.error(err);
    return { error: "Could not create your agent. Please try again." };
  }
}

export type UpdateAgentInput = {
  name?: string;
  avatar?: string;
  /** An empty string clears the instructions. */
  instructions?: string;
};

/** Update the given fields of one of the user's agents, and re-render the layout so the sidebar and header follow. */
export async function updateAgentAction(agentId: string, input: UpdateAgentInput): Promise<{ error?: string }> {
  const user = await requireUser();
  const changes: { name?: string; avatar?: string; instructions?: string | null } = {};

  if (input?.name !== undefined) {
    const name = String(input.name).trim();
    if (!name) return { error: "Please give your agent a name." };
    if (name.length > AGENT_NAME_MAX) return { error: `Name must be ${AGENT_NAME_MAX} characters or fewer.` };
    changes.name = name;
  }
  if (input?.avatar !== undefined) {
    if (!isAgentAvatarKey(input.avatar)) return { error: "Invalid selection. Please try again." };
    changes.avatar = input.avatar;
  }
  if (input?.instructions !== undefined) {
    const instructions = String(input.instructions).trim();
    if (instructions.length > AGENT_INSTRUCTIONS_MAX)
      return { error: `Instructions must be ${AGENT_INSTRUCTIONS_MAX} characters or fewer.` };
    changes.instructions = instructions || null;
  }
  if (Object.keys(changes).length === 0) return {};

  // Checked against the user's own list first: a malformed id would otherwise be a Postgres uuid error.
  if (!(await getUserAgent(user.id, agentId))) return { error: "This agent no longer exists." };

  try {
    await db
      .update(agents)
      .set({ ...changes, updatedAt: new Date() })
      .where(and(eq(agents.id, agentId), eq(agents.userId, user.id)));
    revalidatePath("/dashboard", "layout");
    return {};
  } catch (err) {
    console.error(err);
    return { error: "Could not save your changes. Please try again." };
  }
}

/** Removes one of the user's agents and everything that belongs to it. Usage rows stay. */
export async function deleteAgentAction(agentId: string): Promise<{ error?: string }> {
  const user = await requireUser();
  if (!(await getUserAgent(user.id, agentId))) return { error: "This agent no longer exists." };

  try {
    const deleted = await deleteOwnedAgent(user.id, agentId);
    if (!deleted) return { error: "This agent no longer exists." };
  } catch (err) {
    console.error(err);
    return { error: "Could not delete this agent. Please try again." };
  }

  revalidatePath("/dashboard", "layout");
  return {};
}
