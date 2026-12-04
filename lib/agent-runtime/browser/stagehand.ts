import { Stagehand, type ModelConfiguration } from "@browserbasehq/stagehand";
import { BrowserError } from "@/lib/agent-runtime/browser/lease";
import { getOpenRouterApiKey, getOpenRouterModel, OPENROUTER_BASE_URL, openRouterHeaders } from "@/lib/agent-runtime/model";

/** Model that picks page elements: the same OpenRouter slug agents run on. Also the name in usage records. */
export function browserModelName(): string {
  return getOpenRouterModel();
}

/**
 * Stagehand picks its client from the text before the first slash. Prefixing the OpenRouter slug
 * with `openai/` keeps that client on the OpenAI-compatible API and sends the full slug
 * (`anthropic/claude-sonnet-5.5`) as the model id.
 */
function stagehandModelName(slug: string): string {
  return `openai/${slug}`;
}

type Middleware = NonNullable<Extract<ModelConfiguration, { modelName: string }>["middleware"]>;

/** Sets `additionalProperties: false` on every object in a JSON schema. */
function closeObjectSchemas(schema: unknown): unknown {
  if (Array.isArray(schema)) return schema.map(closeObjectSchemas);
  if (!schema || typeof schema !== "object") return schema;
  const closed: Record<string, unknown> = Object.fromEntries(
    Object.entries(schema).map(([key, value]) => [key, closeObjectSchemas(value)]),
  );
  if (closed.type === "object" && closed.additionalProperties === undefined) closed.additionalProperties = false;
  return closed;
}

/**
 * Stagehand's act() schema has a nullable nested object, and the AI SDK leaves that object open when it
 * converts zod 4 schemas. OpenAI's strict mode then rejects every act() call, so close them here.
 */
const strictSchemaMiddleware: Middleware = {
  transformParams: async ({ params }) => {
    const format = params.responseFormat;
    if (format?.type !== "json" || !format.schema) return params;
    return { ...params, responseFormat: { ...format, schema: closeObjectSchemas(format.schema) as typeof format.schema } };
  },
};

/**
 * The platform's OpenRouter account drives the browser's model.
 * Chat Completions, not Responses: the AI SDK's Responses client sends `store: true` unless told
 * otherwise, and OpenRouter rejects that.
 */
function resolveBrowserModel(): ModelConfiguration {
  const apiKey = getOpenRouterApiKey();
  if (!apiKey) throw new BrowserError("The browser's model isn't set up on this server.");
  let slug: string;
  try {
    slug = getOpenRouterModel();
  } catch (err) {
    throw new BrowserError(err instanceof Error ? err.message : "OPENROUTER_MODEL is invalid.");
  }
  return {
    modelName: stagehandModelName(slug),
    apiKey,
    baseURL: OPENROUTER_BASE_URL,
    headers: openRouterHeaders(),
    openaiEndpointFormat: "chat",
    middleware: strictSchemaMiddleware,
  };
}

/**
 * Attaches Stagehand to a session we created. `disableAPI` keeps model calls in this process and also
 * skips Stagehand's shutdown supervisor. Without `withModel` it can navigate but not act or extract.
 */
export async function connectStagehand(sessionId: string, withModel = false): Promise<Stagehand> {
  const stagehand = new Stagehand({
    env: "BROWSERBASE",
    apiKey: process.env.BROWSERBASE_API_KEY,
    browserbaseSessionID: sessionId,
    disableAPI: true,
    disablePino: true,
    verbose: 0,
    // Stagehand's log lines can hold page text and prompts.
    logger: () => {},
    selfHeal: true,
    ...(withModel ? { model: resolveBrowserModel() } : {}),
  });
  await stagehand.init();
  return stagehand;
}

export function activePage(stagehand: Stagehand) {
  const page = stagehand.context.activePage() ?? stagehand.context.pages()[0];
  if (!page) throw new BrowserError("The browser has no open page.");
  return page;
}
