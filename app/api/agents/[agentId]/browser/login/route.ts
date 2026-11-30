import type { Stagehand } from "@browserbasehq/stagehand";
import { z } from "zod";
import { getUserAgent } from "@/lib/agents";
import {
  BrowserError,
  addSignedInHost,
  closeSession,
  getBrowserState,
  openSession,
} from "@/lib/agent-runtime/browser/lease";
import { activePage, connectStagehand } from "@/lib/agent-runtime/browser/stagehand";
import { EndpointError, assertPublicHost } from "@/lib/agent-runtime/endpoint";
import type { BrowserLoginEvent } from "@/lib/agent-runtime/protocol";
import { parsePublicUrl } from "@/lib/agent-runtime/tools/read-webpage";
import { getSession } from "@/lib/session";

const LOGIN_SESSION_SECONDS = 600;
const NAVIGATION_TIMEOUT_MS = 30_000;
const POLL_MS = 2_000;

const bodySchema = z.object({ url: z.string().max(2_000) });

type Context = { params: Promise<{ agentId: string }> };

/**
 * Opens the agent's browser on a site and lets the owner sign in through live view, so the agent never
 * sees a password. A session ends when its connection drops, so this response stays open for as long as
 * the dialog does. Closing the dialog ends the session, which saves the login to the agent's context.
 */
export async function POST(request: Request, context: Context) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });
  const { agentId } = await context.params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return Response.json({ error: "This agent no longer exists." }, { status: 404 });

  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!body.success) return Response.json({ error: "Enter a website address." }, { status: 400 });

  let url: URL;
  try {
    const raw = body.data.url.trim();
    url = parsePublicUrl(/^https?:\/\//i.test(raw) ? raw : `https://${raw}`);
    await assertPublicHost(url.href);
  } catch (err) {
    const message = err instanceof EndpointError ? err.message : "Enter a valid website address.";
    return Response.json({ error: message }, { status: 400 });
  }

  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (event: BrowserLoginEvent) => {
        if (!request.signal.aborted) controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`));
      };

      let sessionId: string | undefined;
      let stagehand: Stagehand | undefined;
      try {
        const lease = await openSession({ agentId: agent.id, userId: session.user.id }, "login", LOGIN_SESSION_SECONDS);
        sessionId = lease.sessionId;
        stagehand = await connectStagehand(sessionId);
        await activePage(stagehand).goto(url.href, { waitUntil: "domcontentloaded", timeoutMs: NAVIGATION_TIMEOUT_MS });
        await addSignedInHost(agent.id, url.href);
        send({ type: "ready", liveViewUrl: lease.liveViewUrl });

        // Waits for the user to finish. Hosts seen along the way count too, such as a single sign-on page.
        const deadline = Date.now() + LOGIN_SESSION_SECONDS * 1000;
        let lastUrl = url.href;
        while (!request.signal.aborted && Date.now() < deadline) {
          await new Promise((resolve) => setTimeout(resolve, POLL_MS));
          const { row } = await getBrowserState(agent.id);
          if (row?.sessionId !== sessionId) break;
          const current = activePage(stagehand).url();
          if (current !== lastUrl) {
            lastUrl = current;
            await addSignedInHost(agent.id, current);
          }
          send({ type: "ping" });
        }
      } catch (err) {
        const message =
          err instanceof BrowserError || err instanceof EndpointError
            ? err.message
            : "That site couldn't be opened in the cloud browser. Please try again.";
        if (!(err instanceof BrowserError)) {
          console.error("Browser sign-in failed", { name: err instanceof Error ? err.name : typeof err });
        }
        send({ type: "error", message });
      } finally {
        await stagehand?.close().catch(() => {});
        if (sessionId) await closeSession(agent.id, sessionId);
        if (!request.signal.aborted) controller.close();
      }
    },
  });

  return new Response(stream, {
    headers: { "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-store, no-transform" },
  });
}

/** The owner finished signing in. Ends the session and waits, so the login is saving by the time this returns. */
export async function DELETE(_request: Request, context: Context) {
  const session = await getSession();
  if (!session) return Response.json({ error: "Please sign in again." }, { status: 401 });
  const { agentId } = await context.params;
  const agent = await getUserAgent(session.user.id, agentId);
  if (!agent) return Response.json({ error: "This agent no longer exists." }, { status: 404 });

  const { row } = await getBrowserState(agent.id);
  if (row?.sessionId && row.sessionKind === "login") await closeSession(agent.id, row.sessionId);
  return Response.json({ ok: true });
}
