import { decryptSecret, encryptSecret } from "@/lib/agent-runtime/secrets";

const APPROVAL_TTL_MS = 30 * 60 * 1000;

/** `id` is the card's, and it's what makes the approval usable only once. */
export type ApprovedAction = { id: string; userId: string; agentId: string; action: string; args: Record<string, unknown> };

/**
 * Seals an action the user is being asked about. Tokens go only to the browser, never to the model, so
 * nothing in a web page or email can get one, and what runs is exactly what the card showed.
 */
export function sealApproval(approved: ApprovedAction): string {
  return encryptSecret(JSON.stringify({ ...approved, expiresAt: Date.now() + APPROVAL_TTL_MS }));
}

/** Returns undefined if the token is forged, expired, or belongs to another user or agent. */
export function openApproval(token: string, userId: string, agentId: string): ApprovedAction | undefined {
  try {
    const sealed = JSON.parse(decryptSecret(token));
    if (typeof sealed.id !== "string" || sealed.userId !== userId || sealed.agentId !== agentId || !(sealed.expiresAt > Date.now())) return undefined;
    return sealed;
  } catch {
    return undefined;
  }
}

/** Turns action arguments into label and value rows for the approval card. Nothing is shortened, because the user is approving all of it. */
export function describeArguments(args: Record<string, unknown>): { label: string; value: string }[] {
  return Object.entries(args)
    .filter(([, value]) => value !== null && value !== undefined && value !== "" && !(Array.isArray(value) && value.length === 0))
    .map(([key, value]) => ({
      label: key.replace(/_/g, " ").replace(/^./, (first) => first.toUpperCase()),
      value: typeof value === "string" ? value : JSON.stringify(value, null, 2),
    }));
}
