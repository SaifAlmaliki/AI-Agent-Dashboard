"use client";

import { useCallback, useEffect, useState } from "react";
import { LogIn, Maximize2, MoonStar } from "lucide-react";
import { BrowserLoginDialog } from "@/components/dashboard/browser-login-dialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { BrowserStatus } from "@/lib/agent-runtime/protocol";
import { cn } from "@/lib/utils";

const POLL_MS = 4_000;

/** Watches the agent's real browser while a session is open, and manages its saved logins. */
export function CloudBrowserPreview({ agentId, agentName }: { agentId: string; agentName: string }) {
  const [status, setStatus] = useState<BrowserStatus>();
  const [enlarged, setEnlarged] = useState(false);
  const [signingIn, setSigningIn] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState<string>();

  const refresh = useCallback(async () => {
    const response = await fetch(`/api/agents/${agentId}/browser`, { cache: "no-store" }).catch(() => undefined);
    if (response?.ok) setStatus(await response.json());
  }, [agentId]);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  async function signOut() {
    setSigningOut(true);
    setError(undefined);
    const response = await fetch(`/api/agents/${agentId}/browser`, { method: "DELETE" }).catch(() => undefined);
    if (!response?.ok) {
      const body: { error?: string } = (await response?.json().catch(() => ({}))) ?? {};
      setError(body.error ?? "That didn't work. Please try again.");
    }
    await refresh();
    setSigningOut(false);
  }

  if (status && !status.available) {
    return (
      <PreviewFrame url="Not set up">
        <p className="flex aspect-video items-center justify-center px-4 text-center text-xs text-muted-foreground">
          The cloud browser isn&apos;t set up on this server.
        </p>
      </PreviewFrame>
    );
  }

  // The user's own sign-in shows in its dialog, and only the agent's session is watched here.
  const session = status?.session?.kind === "agent" ? status.session : null;
  const hosts = status?.signedInHosts ?? [];

  return (
    <div className="flex flex-col gap-3">
      <div>
        {session ? (
          <PreviewFrame url={session.currentUrl ?? "Starting…"} live>
            <LiveView url={session.liveViewUrl} />
            <Button
              variant="secondary"
              size="icon-sm"
              aria-label="Open larger browser view"
              onClick={() => setEnlarged(true)}
              className="absolute right-2 bottom-2 shadow-sm"
            >
              <Maximize2 />
            </Button>
          </PreviewFrame>
        ) : (
          <PreviewFrame url="Sleeping">
            <div className="flex aspect-video flex-col items-center justify-center gap-2 bg-muted/30 text-muted-foreground">
              <MoonStar aria-hidden className="size-5" />
              <p className="text-xs">Computer sleeping…</p>
            </div>
          </PreviewFrame>
        )}
        <p className="mt-2 text-xs text-muted-foreground">
          {session
            ? `${agentName} is using the browser. You're watching live.`
            : `It wakes up when ${agentName} needs it and goes back to sleep when the work is done.`}
        </p>
      </div>

      <div>
        <p className="text-xs font-medium">Signed in to</p>
        <p className="mt-0.5 text-xs break-words text-muted-foreground">
          {hosts.length > 0 ? hosts.join(", ") : "No sites yet"}
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" onClick={() => setSigningIn(true)}>
          <LogIn />
          Sign in to a site
        </Button>
        {hosts.length > 0 && (
          <Button variant="ghost" size="sm" disabled={signingOut} onClick={signOut}>
            Sign out of all
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}

      <Dialog open={enlarged && !!session} onOpenChange={setEnlarged}>
        <DialogContent className="sm:max-w-[min(64rem,calc((100svh-11rem)*16/9))]">
          <DialogHeader>
            <DialogTitle>Cloud Browser</DialogTitle>
            <DialogDescription className="truncate">{session?.currentUrl ?? `${agentName} is starting`}</DialogDescription>
          </DialogHeader>
          {session && (
            <div className="overflow-hidden rounded-lg border">
              <LiveView url={session.liveViewUrl} />
            </div>
          )}
        </DialogContent>
      </Dialog>

      <BrowserLoginDialog
        agentId={agentId}
        open={signingIn}
        onOpenChange={setSigningIn}
        onSignedIn={() => void refresh()}
      />
    </div>
  );
}

/** The browser-window card, whether or not there's a live session to show in it. */
function PreviewFrame({ url, live, children }: { url: string; live?: boolean; children: React.ReactNode }) {
  return (
    <div className="relative overflow-hidden rounded-xl border bg-card shadow-sm">
      <div className="flex h-8 items-center gap-2 border-b bg-muted/50 px-2.5">
        <span aria-hidden className={cn("size-2 shrink-0 rounded-full", live ? "animate-pulse bg-emerald-500" : "bg-muted-foreground/40")} />
        <span className="min-w-0 flex-1 truncate text-[11px] text-muted-foreground">{url}</span>
      </div>
      {children}
    </div>
  );
}

/** Watch-only, so a stray click can't interfere with what the agent is doing. */
function LiveView({ url }: { url: string }) {
  return (
    <iframe
      src={url}
      title="Live view of the agent's browser"
      sandbox="allow-same-origin allow-scripts"
      className="pointer-events-none block aspect-video w-full bg-background"
    />
  );
}
