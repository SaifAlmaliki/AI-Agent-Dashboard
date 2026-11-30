import { MCPServerStreamableHttp } from "@openai/agents";
import { APP_SLUGS } from "@/lib/apps/catalog";
import { getComposio } from "@/lib/apps/composio";

const REQUEST_TIMEOUT_MS = 90_000;
const SEARCH_TOOL = "COMPOSIO_SEARCH_TOOLS";
const EXECUTE_TOOL = "COMPOSIO_MULTI_EXECUTE_TOOL";

type McpTools = Awaited<ReturnType<MCPServerStreamableHttp["listTools"]>>;

/** What one action returned. `error` is the app's or Composio's text, which is only for the model to read. */
export type ActionOutcome = { ok: true; data: unknown } | { ok: false; error: string };

export type AppsMcp = {
  /** Finds actions for a goal. Returns Composio's search response. */
  search: (goal: string, knownFields: string | undefined, signal?: AbortSignal) => Promise<unknown>;
  /** Runs one action. Doesn't throw when the action itself fails, only when Composio can't be reached. */
  execute: (action: string, args: Record<string, unknown>, signal?: AbortSignal) => Promise<ActionOutcome>;
  close: () => Promise<void>;
};

/** Composio replies with JSON inside an MCP text block. */
function parseToolResult(content: unknown): unknown {
  const text = Array.isArray(content)
    ? content
        .filter((part) => part?.type === "text" && typeof part.text === "string")
        .map((part) => part.text)
        .join("")
    : "";
  try {
    return JSON.parse(text);
  } catch {
    return { successful: false, error: text.slice(0, 500) || "The response was empty." };
  }
}

const errorText = (value: unknown): string | undefined => {
  if (!value) return undefined;
  return typeof value === "string" ? value : JSON.stringify(value).slice(0, 1000);
};

/** A failure can show up at any of three levels of the response, so all of them count. */
export function readActionOutcome(parsed: unknown): ActionOutcome {
  const body = parsed as {
    successful?: boolean;
    error?: unknown;
    data?: { results?: { error?: unknown; not_found_message?: unknown; response?: { successful?: boolean; error?: unknown; data?: unknown } }[] };
  };
  const first = body?.data?.results?.[0];
  if (!first) return { ok: false, error: errorText(body?.error) ?? "The action returned no result." };

  const failure = errorText(first.not_found_message) ?? errorText(first.error) ?? errorText(first.response?.error);
  if (failure) return { ok: false, error: failure };
  if (first.response?.successful === false) return { ok: false, error: "The action reported that it failed." };
  if (body.successful === false) return { ok: false, error: errorText(body.error) ?? "The action failed." };
  return { ok: true, data: first.response?.data ?? first.response ?? first };
}

/**
 * One user's Composio session over MCP, opened on first use and closed when the run ends. The session lets
 * in only the catalog's apps, and the run only ever calls search and execute. Composio's other tools stay
 * out of reach: its connection tool would skip our cards, and its sandbox could reach any site.
 */
export function createAppsMcp(userId: string): AppsMcp {
  let opening: Promise<{ server: MCPServerStreamableHttp; tools: McpTools }> | undefined;
  let closed = false;
  let sessionId: string | undefined;

  async function open() {
    const session = await getComposio().create(userId, {
      toolkits: { enable: APP_SLUGS },
      manageConnections: false,
      sandbox: { enable: false },
      mcp: true,
    });
    const server = new MCPServerStreamableHttp({
      url: session.mcp.url,
      name: "composio",
      timeout: REQUEST_TIMEOUT_MS,
      requestInit: { headers: session.mcp.headers },
    });
    try {
      await server.connect();
      return { server, tools: await server.listTools() };
    } catch (err) {
      await server.close().catch(() => {});
      throw err;
    }
  }

  function ensureOpen() {
    if (closed) throw new Error("The apps connection has ended.");
    // A failed attempt isn't kept, so the next call tries again.
    opening ??= open().catch((err) => {
      opening = undefined;
      throw err;
    });
    return opening;
  }

  return {
    async search(goal, knownFields, signal) {
      const { server } = await ensureOpen();
      const parsed = parseToolResult(
        await server.callTool(
          SEARCH_TOOL,
          { queries: [{ use_case: goal, ...(knownFields ? { known_fields: knownFields } : {}) }], session: sessionId ? { id: sessionId } : { generate_id: true } },
          null,
          { signal },
        ),
      ) as { data?: { session?: { id?: string } } };
      sessionId = parsed?.data?.session?.id ?? sessionId;
      return parsed;
    },
    async execute(action, args, signal) {
      const { server, tools } = await ensureOpen();
      const properties = (tools.find((tool) => tool.name === EXECUTE_TOOL)?.inputSchema as { properties?: Record<string, unknown> })?.properties ?? {};
      const input: Record<string, unknown> = { tools: [{ tool_slug: action, arguments: args }] };
      // These depend on the session's settings, and Composio rejects any field its schema doesn't list.
      if ("sync_response_to_workbench" in properties) input.sync_response_to_workbench = false;
      if (sessionId && "session_id" in properties) input.session_id = sessionId;
      return readActionOutcome(parseToolResult(await server.callTool(EXECUTE_TOOL, input, null, { signal })));
    },
    async close() {
      closed = true;
      const current = opening;
      opening = undefined;
      if (current) await current.then(({ server }) => server.close()).catch(() => {});
    },
  };
}
