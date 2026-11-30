import Anthropic from "@anthropic-ai/sdk";
import {
  ModelBehaviorError,
  Usage,
  UserError,
  type AgentInputItem,
  type Model,
  type ModelRequest,
  type ModelResponse,
  type StreamEvent,
  type StreamEventResponseCompleted,
} from "@openai/agents";

type OutputItem = StreamEventResponseCompleted["response"]["output"][number];

type BlockParam = Anthropic.Beta.BetaContentBlockParam;
type MessageParam = Anthropic.Beta.BetaMessageParam;
type Effort = "low" | "medium" | "high" | "xhigh" | "max";

/** Room for a long answer. Streaming keeps a high cap from hitting HTTP timeouts. */
const MAX_TOKENS = 64_000;

/** Lets a request a safety check declines run again on the fallback model Anthropic picks for that kind of refusal. */
const FALLBACK_BETA = "server-side-fallback-2026-07-01";

const REFUSAL_TEXT = "I can't help with that request.";

/** Where a replayed thinking block lives on the SDK's reasoning item. */
const BLOCK_KEY = "anthropicBlock";

export type AnthropicModelOptions = {
  /** How hard the model thinks. Opus 5.5 can't turn thinking off; effort is the only control. */
  effort?: Effort;
  /** Set only for models that accept server-side fallbacks (Opus 5.5, Sonnet 5.5, Fable). */
  fallbacks?: boolean;
};

/**
 * Runs an OpenAI Agents SDK agent on Claude through the official Anthropic SDK. It covers what this app uses:
 * text replies, function tools (including MCP tools, which the SDK hands over as function tools) and streaming.
 * Thinking blocks go back to the model unchanged on the next turn of the same run, which tool use needs.
 */
export class AnthropicAgentModel implements Model {
  constructor(
    private readonly client: Anthropic,
    private readonly model: string,
    private readonly options: AnthropicModelOptions = {},
  ) {}

  async getResponse(request: ModelRequest): Promise<ModelResponse> {
    let done: Extract<StreamEvent, { type: "response_done" }> | undefined;
    for await (const event of this.getStreamedResponse(request)) {
      if (event.type === "response_done") done = event;
    }
    if (!done) throw new ModelBehaviorError("Claude's reply ended before it finished.");
    return { usage: new Usage(done.response.usage), output: done.response.output, responseId: done.response.id };
  }

  async *getStreamedResponse(request: ModelRequest): AsyncIterable<StreamEvent> {
    const stream = this.client.beta.messages.stream(this.buildParams(request), { signal: request.signal });

    let started = false;
    for await (const event of stream) {
      if (!started && event.type === "message_start") {
        started = true;
        yield { type: "response_started" };
      }
      yield { type: "model", event };
      if (event.type === "content_block_delta" && event.delta.type === "text_delta" && event.delta.text) {
        yield { type: "output_text_delta", delta: event.delta.text };
      }
    }

    const message = await stream.finalMessage();
    const output = toOutputItems(message);
    if (message.stop_reason === "refusal") {
      // Every model in the fallback chain declined. Say so instead of ending on a half-written reply.
      yield { type: "output_text_delta", delta: REFUSAL_TEXT };
      output.push(assistantText(REFUSAL_TEXT));
    }
    if (output.length === 0) throw new ModelBehaviorError(`Claude returned an empty reply (${message.stop_reason ?? "no stop reason"}).`);

    const usage = message.usage;
    const cacheRead = usage.cache_read_input_tokens ?? 0;
    const inputTokens = usage.input_tokens + (usage.cache_creation_input_tokens ?? 0) + cacheRead;
    yield {
      type: "response_done",
      response: {
        id: message.id,
        usage: {
          requests: 1,
          inputTokens,
          outputTokens: usage.output_tokens,
          totalTokens: inputTokens + usage.output_tokens,
          inputTokensDetails: { cached_tokens: cacheRead },
        },
        output,
      },
    };
  }

  private buildParams(request: ModelRequest): Anthropic.Beta.MessageCreateParamsStreaming {
    if (request.outputType !== "text") throw new UserError("Structured output isn't supported on the Claude model yet.");
    if (request.prompt || request.previousResponseId || request.conversationId) {
      throw new UserError("Stored prompts and server-side conversation state are OpenAI features, not available on Claude.");
    }

    const { system, messages } = toMessages(request.input, request.systemInstructions);
    const tools = toTools(request);
    const settings = request.modelSettings;
    const effort = toEffort(settings.reasoning?.effort) ?? this.options.effort;

    return {
      model: this.model,
      max_tokens: settings.maxTokens ?? MAX_TOKENS,
      stream: true,
      ...(system && { system }),
      messages,
      ...(tools.length > 0 && { tools, tool_choice: toToolChoice(settings.toolChoice, settings.parallelToolCalls) }),
      ...(effort && { output_config: { effort } }),
      // Caches the longest stable prefix (system, tools, history), so each turn of a tool loop rereads it cheaply.
      cache_control: { type: "ephemeral" },
      ...(this.options.fallbacks && { fallbacks: "default" as const, betas: [FALLBACK_BETA] }),
    };
  }
}

function toEffort(value: unknown): Effort | undefined {
  if (value === "minimal") return "low";
  return value === "low" || value === "medium" || value === "high" || value === "xhigh" || value === "max" ? value : undefined;
}

/** Forced tool use isn't accepted by current Claude models, so "required" or a named tool becomes "auto". */
function toToolChoice(choice: string | undefined, parallel: boolean | undefined): Anthropic.Beta.BetaToolChoice {
  if (choice === "none") return { type: "none" };
  return { type: "auto", ...(parallel === false && { disable_parallel_tool_use: true }) };
}

function toTools(request: ModelRequest): Anthropic.Beta.BetaTool[] {
  const tools: Anthropic.Beta.BetaTool[] = request.tools.map((tool) => {
    if (tool.type !== "function") throw new UserError(`The ${tool.name} tool is an OpenAI hosted tool and can't run on Claude.`);
    return {
      name: tool.name,
      description: tool.description,
      input_schema: tool.parameters as Anthropic.Beta.BetaTool.InputSchema,
    };
  });
  for (const handoff of request.handoffs) {
    tools.push({
      name: handoff.toolName,
      description: handoff.toolDescription,
      input_schema: handoff.inputJsonSchema as Anthropic.Beta.BetaTool.InputSchema,
    });
  }
  return tools;
}

function assistantText(text: string): OutputItem {
  return { type: "message", role: "assistant", status: "completed", content: [{ type: "output_text", text }] };
}

/**
 * One SDK item per content block, in order, so replaying them rebuilds the same assistant turn.
 * After a mid-reply fallback, thinking and tool calls from before the switch are left out, as the API requires.
 */
function toOutputItems(message: Anthropic.Beta.BetaMessage): OutputItem[] {
  let blocks = message.content;
  const lastFallback = blocks.findLastIndex((block) => block.type === "fallback");
  if (lastFallback >= 0) {
    blocks = blocks.filter((block, index) => index > lastFallback || block.type === "text");
  }
  // A tool call cut off by the length limit has incomplete arguments, so it isn't run.
  const cutOff = message.stop_reason === "max_tokens" || message.stop_reason === "model_context_window_exceeded";
  if (cutOff && blocks.at(-1)?.type === "tool_use") blocks = blocks.slice(0, -1);

  const output: OutputItem[] = [];
  for (const block of blocks) {
    if (block.type === "text") {
      if (block.text) output.push(assistantText(block.text));
    } else if (block.type === "tool_use") {
      output.push({
        type: "function_call",
        callId: block.id,
        name: block.name,
        arguments: JSON.stringify(block.input ?? {}),
        status: "completed",
      });
    } else if (block.type === "thinking" || block.type === "redacted_thinking") {
      output.push({ type: "reasoning", content: [], providerData: { [BLOCK_KEY]: block } });
    }
    // Fallback markers and other block types aren't needed again.
  }
  return output;
}

function textOf(content: unknown): string {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  return content
    .map((part) => (part && typeof part === "object" && "text" in part && typeof part.text === "string" ? part.text : ""))
    .join("");
}

function imageBlock(image: unknown): Anthropic.Beta.BetaImageBlockParam | undefined {
  if (typeof image !== "string") return undefined;
  const data = /^data:(image\/(?:png|jpeg|gif|webp));base64,(.+)$/.exec(image);
  if (data) {
    const mediaType = data[1] as "image/png" | "image/jpeg" | "image/gif" | "image/webp";
    return { type: "image", source: { type: "base64", media_type: mediaType, data: data[2] } };
  }
  if (/^https:\/\//.test(image)) return { type: "image", source: { type: "url", url: image } };
  return undefined;
}

function userBlocks(content: unknown): BlockParam[] {
  if (typeof content === "string") return content ? [{ type: "text", text: content }] : [];
  if (!Array.isArray(content)) return [];
  const blocks: BlockParam[] = [];
  for (const part of content) {
    if (part?.type === "input_text" && part.text) blocks.push({ type: "text", text: part.text });
    else if (part?.type === "input_image") {
      const image = imageBlock(part.image);
      if (image) blocks.push(image);
    }
  }
  return blocks;
}

function toolResultContent(output: unknown): Anthropic.Beta.BetaToolResultBlockParam["content"] {
  if (typeof output === "string") return output;
  const parts = Array.isArray(output) ? output : [output];
  const blocks: Array<Anthropic.Beta.BetaTextBlockParam | Anthropic.Beta.BetaImageBlockParam> = [];
  for (const part of parts) {
    if (!part || typeof part !== "object") continue;
    if ((part.type === "input_text" || part.type === "text") && part.text) blocks.push({ type: "text", text: part.text });
    else if (part.type === "input_image" || part.type === "image") {
      const image = imageBlock(part.image ?? part.data);
      if (image) blocks.push(image);
    }
  }
  return blocks.length > 0 ? blocks : "(no output)";
}

/**
 * The SDK's history as Messages API turns. Neighbouring items for the same side join one message, so an
 * assistant turn keeps thinking, text and tool calls together and its tool results come back in one user message.
 */
function toMessages(input: string | AgentInputItem[], instructions?: string): { system?: string; messages: MessageParam[] } {
  const systemParts = instructions ? [instructions] : [];
  const messages: MessageParam[] = [];

  const push = (role: "user" | "assistant", blocks: BlockParam[]) => {
    if (blocks.length === 0) return;
    const last = messages.at(-1);
    if (last?.role === role && Array.isArray(last.content)) last.content.push(...blocks);
    else messages.push({ role, content: [...blocks] });
  };

  if (typeof input === "string") {
    push("user", userBlocks(input));
  } else {
    for (const item of input) {
      if (item.type === "reasoning") {
        const block = item.providerData?.[BLOCK_KEY] as BlockParam | undefined;
        // Reasoning from another provider can't be replayed to Claude.
        if (block) push("assistant", [block]);
      } else if (item.type === "function_call") {
        let args: unknown = {};
        try {
          args = item.arguments ? JSON.parse(item.arguments) : {};
        } catch {
          args = {};
        }
        push("assistant", [{ type: "tool_use", id: item.callId, name: item.name, input: args as Record<string, unknown> }]);
      } else if (item.type === "function_call_result") {
        push("user", [{ type: "tool_result", tool_use_id: item.callId, content: toolResultContent(item.output) }]);
      } else if (item.type === "message" || (item.type === undefined && "role" in item)) {
        const message = item as Extract<AgentInputItem, { role: string }>;
        if (message.role === "system") {
          const text = textOf(message.content);
          if (text) systemParts.push(text);
        } else if (message.role === "assistant") {
          const text = textOf(message.content);
          if (text) push("assistant", [{ type: "text", text }]);
        } else {
          push("user", userBlocks(message.content));
        }
      } else {
        throw new UserError(`Claude can't replay a "${item.type}" item from the run history.`);
      }
    }
  }

  // The Messages API needs the conversation to start with the user.
  if (messages[0]?.role !== "user") messages.unshift({ role: "user", content: "(continue)" });
  return { system: systemParts.join("\n\n") || undefined, messages };
}
