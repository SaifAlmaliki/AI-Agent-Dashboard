/** Agent avatars (stored in `agents.avatar`). Artwork lives in components/dashboard/agent-avatar.tsx. */
export const AGENT_AVATARS = [
  { key: "bot", label: "Happy robot" },
  { key: "visor", label: "Astronaut" },
  { key: "joy", label: "Cool sun" },
  { key: "cat", label: "DJ cat" },
  { key: "bear", label: "Dapper bear" },
  { key: "bunny", label: "Aviator bunny" },
  { key: "owl", label: "Professor owl" },
  { key: "ghost", label: "Cheeky ghost" },
  { key: "cloud", label: "Sleepy storm cloud" },
  { key: "alien", label: "Three-eyed alien" },
] as const;

export type AgentAvatarKey = (typeof AGENT_AVATARS)[number]["key"];

export const DEFAULT_AGENT_AVATAR: AgentAvatarKey = "bot";
export const AGENT_NAME_MAX = 40;
export const AGENT_INSTRUCTIONS_MAX = 4000;

export function isAgentAvatarKey(v: string): v is AgentAvatarKey {
  return AGENT_AVATARS.some((a) => a.key === v);
}
