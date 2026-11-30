"use client";

import { ExternalLink, LoaderCircle, Plug, RefreshCw } from "lucide-react";
import type { ConnectState } from "@/components/apps/use-app-connect";
import { Button } from "@/components/ui/button";

/** The connect control and its in-between states, the same on the Apps page and in the chat. */
export function ConnectControl({
  state,
  appName,
  reconnect,
  onConnect,
  onCancel,
}: {
  state: ConnectState;
  appName: string;
  reconnect?: boolean;
  onConnect: () => void;
  onCancel: () => void;
}) {
  if (state.phase === "waiting") {
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground" role="status">
        <span className="flex items-center gap-1.5">
          <LoaderCircle aria-hidden className="size-3.5 animate-spin text-primary" />
          {state.blocked ? `Your browser blocked the ${appName} window.` : `Finish signing in to ${appName} in the new window…`}
        </span>
        <a href={state.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
          {state.blocked ? "Open it here" : "Open it again"}
          <ExternalLink aria-hidden className="size-3" />
        </a>
        <button type="button" onClick={onCancel} className="font-medium hover:text-foreground">
          Cancel
        </button>
      </div>
    );
  }
  return (
    <Button size="sm" className="w-fit" onClick={onConnect} disabled={state.phase === "starting"}>
      {state.phase === "starting" ? <LoaderCircle className="animate-spin" /> : reconnect ? <RefreshCw /> : <Plug />}
      {reconnect ? "Reconnect" : "Connect"} {appName}
    </Button>
  );
}
