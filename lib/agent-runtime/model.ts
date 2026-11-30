import Anthropic from "@anthropic-ai/sdk";
import { OpenAIProvider, gpt5ReasoningSettingsRequired, type Model, type ModelSettings } from "@openai/agents";
import { AnthropicAgentModel } from "@/lib/agent-runtime/anthropic-model";
import { AgentRunError } from "@/lib/agent-runtime/errors";

/** `name` is the model's id, for usage records. */
export type ResolvedModel = { model: Model; modelSettings: ModelSettings; name: string };

/** Which company's model the platform's agents run on, set with `AI_PROVIDER`. */
export type AiProvider = "openai" | "anthropic";

/** OpenAI's model: agents when the provider is OpenAI, and always the cloud browser. */
export const OPENAI_MODEL_NAME = "gpt-5.4";

/** Claude's model: agents and web search when the provider is Anthropic. */
export const ANTHROPIC_MODEL_NAME = "claude-opus-5-5";

/** Shown wherever the UI names the model agents run on. */
export const BUILTIN_MODEL_LABEL = "XBoard AI";

/** `AI_PROVIDER=anthropic` switches agents to Claude; anything else, or unset, keeps OpenAI. */
export function getAiProvider(): AiProvider {
  return process.env.AI_PROVIDER?.trim().toLowerCase() === "anthropic" ? "anthropic" : "openai";
}

let anthropicClient: Anthropic | undefined;

/** One client for the server, on the platform's own Anthropic key. */
export function getAnthropicClient(): Anthropic | undefined {
  const apiKey = process.env.ANTHROPIC_API_KEY;
  if (!apiKey) return undefined;
  anthropicClient ??= new Anthropic({ apiKey });
  return anthropicClient;
}

/** Every agent runs on the platform's own account with the provider picked in `AI_PROVIDER`. */
export async function resolveAgentModel(): Promise<ResolvedModel> {
  if (getAiProvider() === "anthropic") {
    const client = getAnthropicClient();
    if (!client) throw new AgentRunError("The built-in model isn't set up on this server yet.");
    // Medium effort matches the OpenAI side; refusals retry on Anthropic's fallback model.
    const model = new AnthropicAgentModel(client, ANTHROPIC_MODEL_NAME, { effort: "medium", fallbacks: true });
    return { model, modelSettings: {}, name: ANTHROPIC_MODEL_NAME };
  }

  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) throw new AgentRunError("The built-in model isn't set up on this server yet.");

  const name = OPENAI_MODEL_NAME;
  const model = await new OpenAIProvider({ apiKey, useResponses: true }).getModel(name);
  // The SDK defaults newer GPT-5 models to no reasoning; agents should think before they answer.
  const modelSettings: ModelSettings = gpt5ReasoningSettingsRequired(name) ? { reasoning: { effort: "medium" } } : {};
  return { model, modelSettings, name };
}
