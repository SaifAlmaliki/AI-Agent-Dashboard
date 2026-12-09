import { hasSecretsKey } from "./agent-runtime/secrets.ts";

/** Settings that leave a feature half working without any visible error. Logged once when the server starts. */
export function configWarnings(env: Record<string, string | undefined> = process.env): string[] {
  const warnings: string[] = [];
  if (env.COMPOSIO_API_KEY && !hasSecretsKey(env.AGENT_SECRETS_KEY)) {
    warnings.push(
      "AGENT_SECRETS_KEY is missing or isn't 32 bytes of base64, so connected apps can read but approval cards can't be created: agents can't send, post or change anything. Generate one with: openssl rand -base64 32",
    );
  }
  return warnings;
}
