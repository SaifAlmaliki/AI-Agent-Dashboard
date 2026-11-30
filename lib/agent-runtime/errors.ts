import { MaxTurnsExceededError } from "@openai/agents";
import { EndpointError } from "@/lib/agent-runtime/endpoint";

/** A failure whose message is written for the end user. */
export class AgentRunError extends Error {}

function findStatus(err: unknown): number | undefined {
  // The SDK can wrap provider errors, so look one level down as well.
  for (const candidate of [err, (err as { cause?: unknown })?.cause]) {
    const status = (candidate as { status?: unknown })?.status;
    if (typeof status === "number") return status;
  }
  return undefined;
}

/**
 * Maps a failed run to a message for the chat. Provider error text is never forwarded or logged,
 * since it can quote request details.
 */
export function describeRunError(err: unknown, agentId: string): string {
  if (err instanceof AgentRunError || err instanceof EndpointError) return err.message;
  if (err instanceof MaxTurnsExceededError) return "The agent took too many steps on this request. Try narrowing it down.";

  const status = findStatus(err);
  console.error("Agent run failed", { agentId, name: err instanceof Error ? err.name : typeof err, status });

  switch (status) {
    case 429:
      return "The model is busy right now. Please try again shortly.";
    default:
      return "The agent couldn't reach its model. Please try again.";
  }
}
