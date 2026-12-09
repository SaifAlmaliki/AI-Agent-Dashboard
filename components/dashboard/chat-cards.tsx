"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Check, CheckCircle2, CircleAlert, LoaderCircle, ShieldCheck, X } from "lucide-react";
import { AppLogo } from "@/components/apps/app-logo";
import { ConnectControl } from "@/components/apps/connect-button";
import { fetchAppConnection, useAppConnect } from "@/components/apps/use-app-connect";
import { Button } from "@/components/ui/button";
import type { ApprovalOutcome, AppApproval, ResultBlock, ResultCard } from "@/lib/agent-runtime/protocol";
import { UNREADABLE_CARD_NOTE } from "@/lib/agent-runtime/read-card";
import { getApp } from "@/lib/apps/catalog";
import { cn } from "@/lib/utils";

/** The frame all chat cards share. */
export function CardFrame({ logo, title, subtitle, children, tone, className }: { logo?: string | null; title: string; subtitle?: string | null; children?: React.ReactNode; tone?: "muted"; className?: string }) {
  return (
    <section className={cn("w-full max-w-xl overflow-hidden rounded-xl border bg-card text-sm shadow-xs", tone === "muted" && "bg-muted/30", className)}>
      <header className="flex items-start gap-3 p-3.5">
        {logo && <AppLogo slug={logo} className="size-9 rounded-lg" />}
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">{subtitle}</p>}
        </div>
      </header>
      {children}
    </section>
  );
}

/** Asks the user to connect an app the agent needs, then hands the conversation back to the agent. */
export function AppConnectCard({
  slug,
  reason,
  reconnect,
  onConnected,
}: {
  slug: string;
  reason: string;
  reconnect: boolean;
  onConnected: (appName: string) => void;
}) {
  const appName = getApp(slug)?.name ?? slug;
  const [alreadyConnected, setAlreadyConnected] = useState(false);
  const clicked = useRef(false);
  const { state, connect, cancel } = useAppConnect(slug, () => {
    // Only a connection made from this card continues the chat by itself.
    if (clicked.current) onConnected(appName);
  });

  // The user may have connected it on the Apps page while this card was on screen, or before reopening this chat.
  useEffect(() => {
    const refresh = () => {
      // Once the user clicks Connect, the connect flow reports the result and continues the chat.
      if (clicked.current) return;
      void fetchAppConnection(slug).then((connection) => setAlreadyConnected(connection?.status === "connected"));
    };
    refresh();
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [slug]);

  const connected = state.phase === "connected" || alreadyConnected;

  if (connected) {
    return (
      <CardFrame logo={slug} title={`${appName} is connected`} tone="muted">
        {alreadyConnected && state.phase !== "connected" && (
          <div className="border-t px-3.5 py-3">
            <Button size="sm" variant="outline" onClick={() => onConnected(appName)}>
              <Check />
              Continue with {appName}
            </Button>
          </div>
        )}
      </CardFrame>
    );
  }

  return (
    <CardFrame logo={slug} title={reconnect ? `Reconnect ${appName}` : `Connect ${appName}`} subtitle={reason}>
      <div className="flex flex-col gap-2 border-t bg-muted/30 px-3.5 py-3">
        <ConnectControl
          state={state}
          appName={appName}
          reconnect={reconnect}
          onConnect={() => {
            clicked.current = true;
            void connect();
          }}
          onCancel={cancel}
        />
        {state.phase === "error" && (
          <p role="alert" className="text-xs text-destructive">
            {state.message}
          </p>
        )}
        <p className="text-[11px] text-muted-foreground">You sign in with {appName} directly. The agent never sees your password.</p>
      </div>
    </CardFrame>
  );
}

/** A Connect card from earlier in the conversation. The chat has moved on, so connecting from here wouldn't continue anything. */
export function PastConnectCard({ slug, reason }: { slug: string; reason: string }) {
  return <CardFrame logo={slug} title={`Asked to connect ${getApp(slug)?.name ?? slug}`} subtitle={reason} tone="muted" />;
}

type ApprovalState =
  | { phase: "waiting" }
  | { phase: "running" }
  | { phase: "declined" }
  | { phase: "expired" }
  | { phase: "finished"; ok: boolean; message: string };

/** Where a saved card picks up. An approval with no result started running and never reported back, so it may have gone through. */
function approvalStateFrom(outcome: ApprovalOutcome | undefined, appName: string): ApprovalState {
  if (!outcome) return { phase: "waiting" };
  if (outcome.status !== "approved") return { phase: outcome.status };
  return {
    phase: "finished",
    ok: outcome.ok === true,
    message: outcome.message ?? `We can't tell whether this went through. Check ${appName} before trying again.`,
  };
}

/** Shows exactly what will run. Approving runs it on the server without going back through the model. */
export function AppApprovalCard({
  agentId,
  approval,
  outcome,
  onFinished,
}: {
  agentId: string;
  approval: AppApproval;
  outcome?: ApprovalOutcome;
  onFinished: (display: string, forAgent: string) => void;
}) {
  const appName = getApp(approval.app)?.name ?? approval.app;
  const [state, setState] = useState<ApprovalState>(() => approvalStateFrom(outcome, appName));
  const label = `${appName}: ${approval.action}`;

  async function approve() {
    setState({ phase: "running" });
    const response = await fetch(`/api/agents/${agentId}/apps/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: approval.token }),
    }).catch(() => undefined);

    if (!response) {
      // The request may have got through, so running it again could do it twice.
      setState({ phase: "finished", ok: false, message: `We lost the connection and can't tell whether this went through. Check ${appName} before trying again.` });
      return;
    }
    const body: { ok?: boolean; message?: string; error?: string; forAgent?: string } = await response.json().catch(() => ({}));
    const ok = response.ok && body.ok === true;
    const message = body.message ?? body.error ?? "That didn't work.";
    setState({ phase: "finished", ok, message });
    // Answered already, perhaps in another tab, so that answer is the one the agent heard about.
    if (response.status === 409) return;
    onFinished(`Approved: ${label}`, `I approved "${label}". ${body.forAgent ?? message} Do only what's left of my request, without repeating any search or action you've already done. If nothing is left, confirm in one short sentence.`);
  }

  async function decline() {
    setState({ phase: "running" });
    const response = await fetch(`/api/agents/${agentId}/apps/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: approval.token, decline: true }),
    }).catch(() => undefined);
    if (response?.status === 409) {
      setState({ phase: "finished", ok: false, message: "You've already answered this request." });
      return;
    }
    // Anything else still counts as declined, because nothing runs without an approval.
    setState({ phase: "declined" });
    onFinished(`Declined: ${label}`, `I declined "${label}". It did not run. Don't try it again unless I ask.`);
  }

  return (
    <CardFrame logo={approval.app} title={`Approve: ${approval.action}`} subtitle={approval.reason}>
      {approval.fields.length > 0 && (
        <dl className="max-h-72 divide-y overflow-y-auto border-t">
          {approval.fields.map((field) => (
            <div key={field.label} className="grid gap-0.5 px-3.5 py-2 sm:grid-cols-[7.5rem_1fr] sm:gap-3">
              <dt className="truncate text-xs text-muted-foreground">{field.label}</dt>
              <dd className="min-w-0 text-xs break-words whitespace-pre-wrap">{field.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <footer className="flex flex-wrap items-center gap-2 border-t bg-muted/30 px-3.5 py-3">
        {state.phase === "waiting" && (
          <>
            <Button size="sm" onClick={approve}>
              <Check />
              Approve
            </Button>
            <Button size="sm" variant="outline" onClick={decline}>
              <X />
              Decline
            </Button>
            <span className="ml-auto flex items-center gap-1 text-[11px] text-muted-foreground">
              <ShieldCheck aria-hidden className="size-3.5" />
              Nothing runs until you approve
            </span>
          </>
        )}
        {state.phase === "running" && (
          <span role="status" className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <LoaderCircle aria-hidden className="size-3.5 animate-spin text-primary" />
            Running…
          </span>
        )}
        {state.phase === "declined" && <span className="text-xs text-muted-foreground">Declined. Nothing was changed.</span>}
        {state.phase === "expired" && <span className="text-xs text-muted-foreground">This request expired, so nothing was changed. Ask the agent if you still want it.</span>}
        {state.phase === "finished" && (
          <span role={state.ok ? "status" : "alert"} className={cn("flex items-center gap-1.5 text-xs", !state.ok && "text-destructive")}>
            {state.ok ? <CheckCircle2 aria-hidden className="size-3.5 text-emerald-600" /> : <CircleAlert aria-hidden className="size-3.5" />}
            {state.message}
          </span>
        )}
      </footer>
    </CardFrame>
  );
}

function ResultBlockView({ block }: { block: ResultBlock }) {
  switch (block.kind) {
    case "list":
      return (
        <ul className="divide-y">
          {block.items.map((item, index) => {
            const body = (
              <>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1 font-medium">
                    <span className="truncate">{item.title}</span>
                    {item.url && <ArrowUpRight aria-hidden className="size-3 shrink-0 text-muted-foreground" />}
                  </span>
                  {item.subtitle && <span className="mt-0.5 line-clamp-2 block text-xs leading-relaxed text-muted-foreground">{item.subtitle}</span>}
                </span>
                {item.meta && <span className="max-w-[35%] shrink-0 truncate text-xs text-muted-foreground">{item.meta}</span>}
              </>
            );
            return (
              <li key={index}>
                {item.url ? (
                  <a href={item.url} target="_blank" rel="noopener noreferrer nofollow" className="flex items-start gap-3 px-3.5 py-2.5 transition-colors hover:bg-muted/50">
                    {body}
                  </a>
                ) : (
                  <div className="flex items-start gap-3 px-3.5 py-2.5">{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      );
    case "fields":
      return (
        <dl className="divide-y">
          {block.fields.map((field, index) => (
            <div key={index} className="grid gap-0.5 px-3.5 py-2 sm:grid-cols-[7.5rem_1fr] sm:gap-3">
              <dt className="truncate text-xs text-muted-foreground">{field.label}</dt>
              <dd className="min-w-0 text-xs break-words whitespace-pre-wrap">{field.value}</dd>
            </div>
          ))}
        </dl>
      );
    case "table":
      return (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-muted/40 text-muted-foreground">
              <tr>
                {block.columns.map((column, index) => (
                  <th key={index} scope="col" className="px-3.5 py-2 font-medium whitespace-nowrap">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {block.rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {row.map((cell, cellIndex) => (
                    <td key={cellIndex} className="px-3.5 py-2 align-top">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "text":
      return <p className="px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap">{block.text}</p>;
  }
}

/** Where a saved card can't be read: a note, never data or actions. */
export function UnreadableCardNote() {
  return <p className="text-xs text-muted-foreground">{UNREADABLE_CARD_NOTE}</p>;
}

export function ResultCardView({ card }: { card: ResultCard }) {
  return (
    <CardFrame logo={card.app} title={card.title} subtitle={card.summary}>
      <div className="divide-y border-t">
        {card.blocks.map((block, index) => (
          <ResultBlockView key={index} block={block} />
        ))}
      </div>
    </CardFrame>
  );
}
