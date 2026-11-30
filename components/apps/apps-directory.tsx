"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { format } from "date-fns";
import { AlertCircle, ArrowUpRight, CheckCircle2, CircleAlert, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { AppLogo } from "@/components/apps/app-logo";
import { ConnectControl } from "@/components/apps/connect-button";
import { useAppConnect } from "@/components/apps/use-app-connect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { APP_CATEGORIES, APPS, type AppConnection, type AppConnectionStatus, type AppInfo } from "@/lib/apps/catalog";
import { cn } from "@/lib/utils";

type Filter = "all" | "connected" | "available";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "connected", label: "Connected" },
  { value: "available", label: "Not connected" },
];

export function AppsDirectory({
  initialConnections,
  loadFailed,
  available,
  setupHint,
}: {
  initialConnections: AppConnection[];
  loadFailed: boolean;
  available: boolean;
  setupHint?: string;
}) {
  const [connections, setConnections] = useState(() => new Map(initialConnections.map((connection) => [connection.slug, connection])));
  const [failed, setFailed] = useState(loadFailed);
  const [refreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [selectedSlug, setSelectedSlug] = useState<string>();

  const statusOf = useCallback((slug: string): AppConnectionStatus => connections.get(slug)?.status ?? "not_connected", [connections]);
  const update = useCallback((connection: AppConnection) => {
    setConnections((current) => new Map(current).set(connection.slug, connection));
  }, []);

  const reload = useCallback(async () => {
    setRefreshing(true);
    const response = await fetch("/api/apps", { cache: "no-store" }).catch(() => undefined);
    if (response?.ok) {
      const body: { connections: AppConnection[] } = await response.json();
      setConnections(new Map(body.connections.map((connection) => [connection.slug, connection])));
      setFailed(false);
    } else {
      setFailed(true);
    }
    setRefreshing(false);
  }, []);

  // Connections can finish after the details dialog closes, or in another tab.
  useEffect(() => {
    if (!available) return;
    window.addEventListener("focus", reload);
    return () => window.removeEventListener("focus", reload);
  }, [available, reload]);

  const connectedCount = APPS.filter((app) => statusOf(app.slug) === "connected").length;

  const groups = useMemo(() => {
    const search = query.trim().toLowerCase();
    const visible = APPS.filter((app) => {
      const status = statusOf(app.slug);
      if (filter === "connected" && status !== "connected") return false;
      if (filter === "available" && status === "connected") return false;
      return !search || `${app.name} ${app.category} ${app.description}`.toLowerCase().includes(search);
    });
    return APP_CATEGORIES.map((category) => ({ category, apps: visible.filter((app) => app.category === category) })).filter((group) => group.apps.length > 0);
  }, [filter, query, statusOf]);

  const selected = APPS.find((app) => app.slug === selectedSlug);
  const canConnect = available && !failed;

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 p-4 sm:p-6 lg:p-8">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-bold tracking-tight">Apps</h1>
          <p className="mt-1 text-sm text-muted-foreground">Connect the tools you use, and your agents can read from them and work in them.</p>
        </div>
        {available && !failed && (
          <p className="text-sm text-muted-foreground tabular-nums">
            <span className="font-semibold text-foreground">{connectedCount}</span> of {APPS.length} connected
          </p>
        )}
      </header>

      {!available && (
        <Notice icon={<CircleAlert />} title="App connections aren't set up yet">
          {setupHint ?? "You can look through the apps here, but connecting them isn't available right now."}
        </Notice>
      )}
      {available && failed && (
        <Notice
          icon={<AlertCircle />}
          title="We couldn't load your connections"
          action={
            <Button variant="outline" size="sm" onClick={reload} disabled={refreshing}>
              <RefreshCw className={cn(refreshing && "animate-spin")} />
              Try again
            </Button>
          }
        >
          Your apps are fine. We just can&apos;t see their status right now.
        </Notice>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-52 flex-1 sm:max-w-xs">
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search apps" aria-label="Search apps" className="pl-9" />
        </div>
        <div role="group" aria-label="Filter apps" className="flex rounded-lg bg-muted p-0.5">
          {FILTERS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
              className={cn(
                "rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground",
                filter === value && "bg-background text-foreground shadow-sm",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {groups.length === 0 ? (
        <div className="flex flex-col items-center rounded-2xl border border-dashed px-6 py-14 text-center">
          <p className="text-sm font-semibold">{filter === "connected" && !query ? "No apps connected yet" : "No apps match"}</p>
          <p className="mt-1 text-sm text-muted-foreground">
            {filter === "connected" && !query ? "Connect one, and your agents can start using it." : "Try a different search or filter."}
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-8">
          {groups.map(({ category, apps }) => (
            <section key={category} aria-labelledby={`apps-${category}`}>
              <h2 id={`apps-${category}`} className="mb-3 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                {category}
              </h2>
              <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {apps.map((app) => (
                  <li key={app.slug}>
                    <AppCard app={app} status={statusOf(app.slug)} onOpen={() => setSelectedSlug(app.slug)} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}

      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <ShieldCheck aria-hidden className="size-4 shrink-0" />
        Agents read from your apps freely, but they ask you first before sending, changing or deleting anything.
      </p>

      {selected && (
        <AppDetailsDialog
          key={selected.slug}
          app={selected}
          connection={connections.get(selected.slug)}
          canConnect={canConnect}
          onUpdate={update}
          onClose={() => setSelectedSlug(undefined)}
        />
      )}
    </div>
  );
}

function Notice({ icon, title, action, children }: { icon: React.ReactNode; title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl border bg-card px-4 py-3 [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-muted-foreground">
      {icon}
      <div className="min-w-0 flex-1 basis-60">
        <p className="text-sm font-medium">{title}</p>
        <p className="text-xs text-muted-foreground">{children}</p>
      </div>
      {action}
    </div>
  );
}

function StatusBadge({ status }: { status: AppConnectionStatus }) {
  if (status === "connected") {
    return (
      <Badge variant="secondary" className="bg-emerald-500/10 text-emerald-700 dark:text-emerald-400">
        <CheckCircle2 />
        Connected
      </Badge>
    );
  }
  if (status === "expired") {
    return (
      <Badge variant="secondary" className="bg-amber-500/10 text-amber-700 dark:text-amber-400">
        <CircleAlert />
        Needs reconnecting
      </Badge>
    );
  }
  return <span className="text-xs text-muted-foreground">Not connected</span>;
}

function AppCard({ app, status, onOpen }: { app: AppInfo; status: AppConnectionStatus; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="group flex h-full w-full flex-col gap-3 rounded-xl border bg-card p-4 text-left transition-colors outline-none hover:border-primary/40 focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="flex items-start gap-3">
        <AppLogo slug={app.slug} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold">{app.name}</span>
          <span className="mt-0.5 line-clamp-2 block text-xs leading-relaxed text-muted-foreground">{app.description}</span>
        </span>
      </span>
      <span className="mt-auto flex items-center justify-between gap-2">
        <StatusBadge status={status} />
        <span className="text-xs font-medium text-primary opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">Details</span>
      </span>
    </button>
  );
}

function AppDetailsDialog({
  app,
  connection,
  canConnect,
  onUpdate,
  onClose,
}: {
  app: AppInfo;
  connection: AppConnection | undefined;
  canConnect: boolean;
  onUpdate: (connection: AppConnection) => void;
  onClose: () => void;
}) {
  const status = connection?.status ?? "not_connected";
  const { state, connect, cancel } = useAppConnect(app.slug, onUpdate);
  const [confirming, setConfirming] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [error, setError] = useState<string>();

  const shownError = error ?? (state.phase === "error" ? state.message : undefined);

  async function disconnect() {
    setDisconnecting(true);
    setError(undefined);
    const response = await fetch(`/api/apps/${app.slug}`, { method: "DELETE" }).catch(() => undefined);
    if (response?.ok) {
      const body: { connection: AppConnection } = await response.json();
      onUpdate(body.connection);
      cancel();
      setConfirming(false);
    } else {
      const body: { error?: string } = (await response?.json().catch(() => ({}))) ?? {};
      setError(body.error ?? "We couldn't disconnect. Please try again.");
    }
    setDisconnecting(false);
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <div className="flex items-center gap-3 pr-6">
            <AppLogo slug={app.slug} className="size-11" />
            <div className="min-w-0">
              <DialogTitle className="truncate">{app.name}</DialogTitle>
              <DialogDescription>{app.category}</DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <div className="flex flex-col gap-4 text-sm">
          <p className="text-muted-foreground">{app.description}</p>

          <div>
            <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">What your agents can do</h3>
            <ul className="flex flex-col gap-1.5">
              {app.capabilities.map((capability) => (
                <li key={capability} className="flex items-start gap-2">
                  <CheckCircle2 aria-hidden className="mt-0.5 size-3.5 shrink-0 text-primary" />
                  {capability}
                </li>
              ))}
            </ul>
          </div>

          <dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2 rounded-lg bg-muted/50 px-3 py-2.5 text-xs">
            <dt className="text-muted-foreground">Status</dt>
            <dd className="justify-self-end">
              <StatusBadge status={status} />
            </dd>
            {connection?.connectedAt && (
              <>
                <dt className="text-muted-foreground">Connected on</dt>
                <dd className="justify-self-end font-medium">{format(new Date(connection.connectedAt), "MMM d, yyyy")}</dd>
              </>
            )}
            <dt className="text-muted-foreground">Sign-in handled by</dt>
            <dd className="justify-self-end">
              <a href={`https://docs.composio.dev/toolkits/${app.slug}`} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-0.5 font-medium hover:underline">
                Composio
                <ArrowUpRight aria-hidden className="size-3" />
              </a>
            </dd>
          </dl>

          {shownError && (
            <p role="alert" className="text-xs text-destructive">
              {shownError}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2">
          {status === "connected" ? (
            confirming ? (
              <>
                <p className="mr-auto text-xs text-muted-foreground">Agents will lose access to {app.name}.</p>
                <Button variant="outline" size="sm" onClick={() => setConfirming(false)} disabled={disconnecting}>
                  Keep
                </Button>
                <Button variant="destructive" size="sm" onClick={disconnect} disabled={disconnecting}>
                  {disconnecting ? "Disconnecting…" : "Disconnect"}
                </Button>
              </>
            ) : (
              <Button variant="outline" size="sm" onClick={() => setConfirming(true)} disabled={!canConnect}>
                Disconnect
              </Button>
            )
          ) : canConnect ? (
            <ConnectControl state={state} appName={app.name} reconnect={status === "expired"} onConnect={connect} onCancel={cancel} />
          ) : (
            <p className="text-xs text-muted-foreground">Connecting isn&apos;t available right now.</p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
