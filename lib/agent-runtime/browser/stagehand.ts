import { Stagehand, type ModelConfiguration } from "@browserbasehq/stagehand";
import { BrowserError } from "@/lib/agent-runtime/browser/lease";
import { OPENAI_MODEL_NAME } from "@/lib/agent-runtime/model";

/** Model that picks page elements: the same one agents run on. Also the name in usage records. */
export const BROWSER_MODEL_NAME = `openai/${OPENAI_MODEL_NAME}`;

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

/** The platform's own OpenAI account drives the browser's model. */
function resolveBrowserModel(): ModelConfiguration {
  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) throw new BrowserError("The browser's model isn't set up on this server.");
  return { modelName: BROWSER_MODEL_NAME, apiKey, middleware: strictSchemaMiddleware };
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
