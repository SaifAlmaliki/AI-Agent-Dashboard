import { forgetBrowser } from "@/lib/agent-runtime/browser/cleanup";
import type { ApiAuth, ApiResult } from "@/lib/api/client";
import { deleteAgentRow } from "@/lib/api/agents";

/**
 * Deletes one of the user's agents. rca-api removes the row first, and with it the chat, widgets, schedules, tasks,
 * approvals and the browser row (token usage stays, so the usage report still counts those runs). Then the cloud-browser
 * login is removed at Browserbase, best effort: a failure is logged and reported as `browserForgotten: false`, and the
 * agent is gone either way.
 */
export async function deleteAgent(auth: ApiAuth, agentId: string): Promise<ApiResult<{ browserForgotten: boolean }>> {
  const result = await deleteAgentRow(auth, agentId);
  if (!result.ok) return result;
  const { browser } = result.data;
  if (!browser) return { ok: true, data: { browserForgotten: true } };
  try {
    return { ok: true, data: { browserForgotten: await forgetBrowser(browser) } };
  } catch (err) {
    console.error("Couldn't remove a cloud browser login while deleting an agent", { name: err instanceof Error ? err.name : typeof err });
    return { ok: true, data: { browserForgotten: false } };
  }
}
