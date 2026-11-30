"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import type { BrowserLoginEvent } from "@/lib/agent-runtime/protocol";

type Stage = { name: "address" } | { name: "starting" } | { name: "live"; liveViewUrl: string } | { name: "saving" };

/**
 * Lets the user sign in to a site in the agent's browser. The session lasts as long as the request, so
 * leaving the dialog any way ends it. With `initialUrl` it opens straight on that site.
 */
export function BrowserLoginDialog({
  agentId,
  open,
  initialUrl,
  reason,
  onOpenChange,
  onSignedIn,
}: {
  agentId: string;
  open: boolean;
  initialUrl?: string;
  reason?: string;
  onOpenChange: (open: boolean) => void;
  /** Called after the user finishes signing in, not when they cancel. */
  onSignedIn?: () => void;
}) {
  const [stage, setStage] = useState<Stage>({ name: "address" });
  const [address, setAddress] = useState("");
  const [error, setError] = useState<string>();
  const request = useRef<AbortController>(undefined);

  async function start(url: string) {
    const controller = new AbortController();
    request.current = controller;
    setError(undefined);
    setStage({ name: "starting" });

    try {
      const response = await fetch(`/api/agents/${agentId}/browser/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        const body: { error?: string } = await response.json().catch(() => ({}));
        throw new Error(body.error ?? "The browser couldn't start. Please try again.");
      }

      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (!line) continue;
          const event: BrowserLoginEvent = JSON.parse(line);
          if (event.type === "ready") setStage({ name: "live", liveViewUrl: event.liveViewUrl });
          else if (event.type === "error") throw new Error(event.message);
        }
      }
      // The stream also ends when the session hits its time limit.
      if (!controller.signal.aborted) {
        setError("The sign-in session ended. Start again if you didn't finish.");
        setStage({ name: "address" });
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(err instanceof Error ? err.message : "The browser couldn't start. Please try again.");
      setStage({ name: "address" });
    }
  }

  /** Ends the session. A closing session saves its cookies, so a cancelled sign-in saves whatever happened too. */
  async function finish() {
    const controller = request.current;
    request.current = undefined;
    await fetch(`/api/agents/${agentId}/browser/login`, { method: "DELETE" }).catch(() => {});
    controller?.abort();
  }

  // Opening from the chat starts on the site right away, and any way of closing ends the session.
  useEffect(() => {
    if (!open) return;
    if (initialUrl) void start(initialUrl);
    else {
      setStage({ name: "address" });
      setError(undefined);
    }
    return () => {
      if (request.current) void finish();
    };
    // Each opening is one session, whatever else changes while it's open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialUrl]);

  async function done() {
    setStage({ name: "saving" });
    await finish();
    onOpenChange(false);
    onSignedIn?.();
  }

  function submitAddress(event: FormEvent) {
    event.preventDefault();
    if (address.trim()) void start(address);
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[min(64rem,calc((100svh-13rem)*16/9))]">
        <DialogHeader>
          <DialogTitle>Sign in to a site</DialogTitle>
          <DialogDescription>
            {reason ? `${reason}. ` : ""}
            You sign in yourself, so the agent never sees your password. The login stays saved for this agent, and the
            agent can then use that site as you, so only sign in where you trust it.
          </DialogDescription>
        </DialogHeader>

        {stage.name === "address" && (
          <form onSubmit={submitAddress} className="flex flex-col gap-2 sm:flex-row">
            <Input
              autoFocus
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              placeholder="github.com/login"
              aria-label="Website address"
            />
            <Button type="submit" disabled={!address.trim()}>
              Open site
            </Button>
          </form>
        )}

        {stage.name === "live" && (
          <iframe
            src={stage.liveViewUrl}
            title="Cloud browser"
            sandbox="allow-same-origin allow-scripts"
            allow="clipboard-read; clipboard-write"
            className="aspect-video w-full rounded-lg border bg-background"
          />
        )}

        {(stage.name === "starting" || stage.name === "saving") && (
          <div className="flex aspect-video w-full items-center justify-center gap-2 rounded-lg border text-sm text-muted-foreground">
            <Spinner />
            {stage.name === "starting" ? "Opening the site…" : "Saving your login…"}
          </div>
        )}

        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}

        {stage.name === "live" && (
          <DialogFooter>
            <Button onClick={done}>I&apos;ve signed in</Button>
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
}
