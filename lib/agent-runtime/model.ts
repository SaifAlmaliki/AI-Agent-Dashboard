import { OpenAIProvider, gpt5ReasoningSettingsRequired, type Model, type ModelSettings } from "@openai/agents";
import OpenAI from "openai";
import { APP_NAME } from "@/components/brand/logo";
import { AgentRunError } from "@/lib/agent-runtime/errors";

/** `name` is the model's id, for usage records. */
export type ResolvedModel = { model: Model; modelSettings: ModelSettings; name: string };

/** OpenRouter's OpenAI-compatible API. Agents, web search and the browser all use it. */
export const OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1";

/** Used when `OPENROUTER_MODEL` is unset. Any OpenRouter slug works, for example `openai/gpt-5.4`. */
export const DEFAULT_OPENROUTER_MODEL = "anthropic/claude-sonnet-5.5";

const MODEL_SLUG = /^[A-Za-z0-9][A-Za-z0-9._-]*\/[A-Za-z0-9][A-Za-z0-9._:@+-]*$/;

/** Shown wherever the UI names the model agents run on. */
export const BUILTIN_MODEL_LABEL = APP_NAME;

/** OpenRouter attributes the app on their rankings. The referer is this app's public URL. */
export function openRouterHeaders(): Record<string, string> {
  return {
    "HTTP-Referer": process.env.NEXT_PUBLIC_APP_URL?.trim() || "http://localhost:3000",
    "X-OpenRouter-Title": APP_NAME,
  };
}

export function getOpenRouterApiKey(): string | undefined {
  const apiKey = process.env.OPENROUTER_API_KEY?.trim();
  return apiKey || undefined;
}

/** The OpenRouter model slug agents, search and the browser share. */
export function getOpenRouterModel(): string {
  const raw = process.env.OPENROUTER_MODEL?.trim();
  if (!raw) return DEFAULT_OPENROUTER_MODEL;
  if (!MODEL_SLUG.test(raw)) {
    throw new Error("OPENROUTER_MODEL must be an OpenRouter slug such as anthropic/claude-sonnet-5.5.");
  }
  return raw;
}

let openRouterClient: OpenAI | undefined;
let openRouterClientKey: string | undefined;

/** One client for the server, on the platform's OpenRouter key. */
export function getOpenRouterClient(): OpenAI | undefined {
  const apiKey = getOpenRouterApiKey();
  if (!apiKey) return undefined;
  if (!openRouterClient || openRouterClientKey !== apiKey) {
    openRouterClient = new OpenAI({ apiKey, baseURL: OPENROUTER_BASE_URL, defaultHeaders: openRouterHeaders() });
    openRouterClientKey = apiKey;
  }
  return openRouterClient;
}

/**
 * Every agent runs through OpenRouter on the platform's key.
 * `store` stays off: OpenRouter's Responses API rejects stored responses.
 */
export async function resolveAgentModel(): Promise<ResolvedModel> {
  const client = getOpenRouterClient();
  if (!client) throw new AgentRunError("The built-in model isn't set up on this server yet.");

  let name: string;
  try {
    name = getOpenRouterModel();
  } catch (err) {
    throw new AgentRunError(err instanceof Error ? err.message : "OPENROUTER_MODEL is invalid.");
  }

  const model = await new OpenAIProvider({ openAIClient: client, useResponses: true }).getModel(name);
  // `anthropic/claude-sonnet-5.5` → `claude-sonnet-5.5`. The SDK's check only recognizes the bare name.
  const bare = name.slice(name.indexOf("/") + 1);
  const modelSettings: ModelSettings = {
    store: false,
    ...(gpt5ReasoningSettingsRequired(bare) ? { reasoning: { effort: "medium" } } : {}),
  };
  return { model, modelSettings, name };
}
