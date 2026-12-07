"use client";

import { useEffect, useState, useTransition } from "react";
import {
  ArrowRight,
  Check,
  CircleAlert,
  Cloud,
  ExternalLink,
  KeyRound,
  Loader2,
  LogOut,
  Rocket,
  Server,
  UserPlus,
} from "lucide-react";
import {
  connectWithApiKeyAction,
  createFirstAdminAction,
  createProjectAction,
  deployServicesAction,
  disconnectCloudhikeAction,
  getSetupStatusAction,
  listProjectsAction,
  projectServicesAction,
  pushDatabaseAction,
  saveApiKeysAction,
  saveCloudhikeEnvAction,
  type ApiKeyInput,
} from "@/app/setup/actions";
import { APP_NAME } from "@/components/brand/logo";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { CloudHikeProject } from "@/lib/setup/cloudhike-api";
import type { SetupStatus } from "@/lib/setup/status";
import { cn } from "@/lib/utils";

const CALLBACK_NOTICES: Record<string, { tone: "ok" | "error"; text: string }> = {
  connected: { tone: "ok", text: "CloudHike.dev is connected. Pick a project below." },
  cancelled: { tone: "error", text: "You cancelled on CloudHike.dev. Connect again when you're ready." },
  failed: { tone: "error", text: "CloudHike.dev didn't finish connecting. Try again, or use an API key." },
  "state-mismatch": { tone: "error", text: "That sign-in link expired. Click Connect again." },
  "no-connect-app": { tone: "error", text: "One-click connect isn't configured in this copy. Use a workspace API key." },
};

type StepState = "idle" | "running" | "done" | "error";
type PipelineStep = { key: string; label: string; state: StepState; detail?: string };

const NEW_PROJECT = "__new__";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export function SetupWizard({ initial, notice }: { initial: SetupStatus; notice?: string }) {
  const [status, setStatus] = useState(initial);
  const backendReady = status.backend.database;
  const banner = notice ? CALLBACK_NOTICES[notice] : undefined;

  async function refresh() {
    const res = await getSetupStatusAction();
    if (res.ok) setStatus(res.status);
  }

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-10 sm:py-16">
      <div className="mb-8 text-center">
        <span className="inline-flex items-center gap-2 rounded-full border border-primary/20 bg-primary/5 px-3 py-1 text-xs font-semibold text-primary">
          <Rocket className="size-3.5" /> First-time setup
        </span>
        <h1 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">Let&apos;s get {APP_NAME} running</h1>
        <p className="mx-auto mt-3 max-w-lg text-muted-foreground">
          {APP_NAME} keeps its database and background jobs on CloudHike.dev. Connect your account and we&apos;ll
          create the project and fill in <code className="font-mono text-sm">.env.local</code> for you.
        </p>
      </div>

      {banner && (
        <div
          className={cn(
            "mb-6 flex items-start gap-2 rounded-xl border px-4 py-3 text-sm",
            banner.tone === "ok"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/30 bg-destructive/10 text-destructive",
          )}
        >
          {banner.tone === "ok" ? <Check className="mt-0.5 size-4 shrink-0" /> : <CircleAlert className="mt-0.5 size-4 shrink-0" />}
          {banner.text}
        </div>
      )}

      <div className="grid gap-5">
        <ConnectStep status={status} onChange={refresh} />
        <BackendStep status={status} onChange={refresh} />
        <ApiKeysStep status={status} onChange={refresh} />
        {backendReady && !status.hasAdmin && <AdminStep onChange={refresh} />}
        <FinishStep ready={backendReady} status={status} />
      </div>
    </div>
  );
}

function StepCard({
  number,
  title,
  description,
  done,
  disabled,
  children,
}: {
  number: number;
  title: string;
  description: string;
  done?: boolean;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <section
      className={cn(
        "rounded-2xl border bg-card p-5 shadow-sm transition-opacity sm:p-6",
        disabled && "pointer-events-none opacity-50",
      )}
      aria-disabled={disabled}
    >
      <div className="flex items-start gap-3">
        <span
          className={cn(
            "flex size-8 shrink-0 items-center justify-center rounded-full text-sm font-bold",
            done ? "bg-emerald-500 text-white" : "bg-primary/10 text-primary",
          )}
        >
          {done ? <Check className="size-4" /> : number}
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold">{title}</h2>
          <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>
          <div className="mt-4">{children}</div>
        </div>
      </div>
    </section>
  );
}

function ErrorText({ children }: { children?: string | null }) {
  if (!children) return null;
  return (
    <p className="mt-3 flex items-start gap-1.5 text-sm text-destructive">
      <CircleAlert className="mt-0.5 size-4 shrink-0" />
      {children}
    </p>
  );
}

/* ── 1. Connect ─────────────────────────────────────────────── */

function ConnectStep({ status, onChange }: { status: SetupStatus; onChange: () => Promise<void> }) {
  const [showKey, setShowKey] = useState(!status.connectAvailable);
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const [redirecting, setRedirecting] = useState(false);

  const submitKey = (e: React.FormEvent) => {
    e.preventDefault();
    start(async () => {
      setError(null);
      const res = await connectWithApiKeyAction(apiKey);
      if (!res.ok) return setError(res.error);
      setApiKey("");
      await onChange();
    });
  };

  const disconnect = () =>
    start(async () => {
      await disconnectCloudhikeAction();
      await onChange();
    });

  return (
    <StepCard
      number={1}
      title="Connect CloudHike.dev"
      description={`Sign in (or sign up free) and allow ${APP_NAME} to create a project in your workspace.`}
      done={status.connected}
    >
      {status.connected ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-emerald-500/10 px-4 py-3 text-sm">
          <span className="flex items-center gap-2 font-medium text-emerald-700 dark:text-emerald-300">
            <Check className="size-4" /> Connected to CloudHike.dev
          </span>
          <Button variant="ghost" size="sm" onClick={disconnect} disabled={pending}>
            <LogOut className="size-3.5" /> Disconnect
          </Button>
        </div>
      ) : (
        <div className="grid gap-3">
          {status.connectAvailable && (
            <a
              href="/api/setup/cloudhike/start"
              onClick={() => setRedirecting(true)}
              className={cn(buttonVariants(), "h-11 w-full rounded-xl text-sm font-semibold sm:w-auto sm:px-6")}
            >
              {redirecting ? <Loader2 className="size-4 animate-spin" /> : <Cloud className="size-4" />}
              Connect CloudHike.dev
            </a>
          )}

          {status.connectAvailable && !showKey && (
            <button
              type="button"
              onClick={() => setShowKey(true)}
              className="w-fit text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
            >
              Use a workspace API key instead
            </button>
          )}

          {showKey && (
            <form onSubmit={submitKey} className="grid gap-2">
              <Label htmlFor="cloudhike-key">Workspace API key</Label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="cloudhike-key"
                  type="password"
                  autoComplete="off"
                  placeholder="icu_…"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  className="h-10 rounded-xl font-mono"
                />
                <Button type="submit" className="h-10 rounded-xl px-5" disabled={pending || !apiKey.trim()}>
                  {pending ? <Loader2 className="size-4 animate-spin" /> : <KeyRound className="size-4" />}
                  Connect
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                Find it on{" "}
                <a
                  href="https://cloudhike.dev/dashboard/coding-agent"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline"
                >
                  CloudHike → Connect MCP <ExternalLink className="size-3" />
                </a>
                . It's kept in a cookie for this setup only, never written to disk.
              </p>
            </form>
          )}
          <ErrorText>{error}</ErrorText>
        </div>
      )}
    </StepCard>
  );
}

/* ── 2. Project + services ─────────────────────────────────── */

function BackendStep({ status, onChange }: { status: SetupStatus; onChange: () => Promise<void> }) {
  const configured = status.backend.database;
  const [projects, setProjects] = useState<CloudHikeProject[] | null>(null);
  const [choice, setChoice] = useState(NEW_PROJECT);
  const [name, setName] = useState("blyzk");
  const [withJobs, setWithJobs] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [steps, setSteps] = useState<PipelineStep[]>([]);
  const [dbOutput, setDbOutput] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    if (!status.connected) return;
    let alive = true;
    listProjectsAction().then((res) => {
      if (!alive) return;
      if (!res.ok) {
        setError(res.error);
        void onChange();
        return;
      }
      setProjects(res.projects);
      const match = res.projects.find((p) => /blyzk|xboard/i.test(p.name));
      if (match) setChoice(match.id);
    });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status.connected]);

  const mark = (key: string, state: StepState, detail?: string) =>
    setSteps((prev) => prev.map((s) => (s.key === key ? { ...s, state, detail } : s)));

  async function run() {
    setError(null);
    setDbOutput(null);
    setRunning(true);
    const services = withJobs ? ["postgres", "jobs"] : ["postgres"];
    setSteps([
      { key: "project", label: choice === NEW_PROJECT ? `Create project “${name.trim()}”` : "Use the selected project", state: "idle" },
      { key: "deploy", label: withJobs ? "Deploy Postgres and Jobs" : "Deploy Postgres", state: "idle" },
      { key: "wait", label: "Wait until the services are ready", state: "idle" },
      { key: "env", label: "Write the keys to .env.local", state: "idle" },
      { key: "db", label: "Create the database tables", state: "idle" },
    ]);

    const stop = (key: string, message: string) => {
      mark(key, "error", message);
      setRunning(false);
    };

    // 1. Project
    mark("project", "running");
    let projectId = choice;
    if (choice === NEW_PROJECT) {
      const res = await createProjectAction(name);
      if (!res.ok) return stop("project", res.error);
      projectId = res.project.id;
      setProjects((p) => [res.project, ...(p ?? [])]);
      setChoice(projectId);
    }
    mark("project", "done");

    // 2. Deploy (services already there come back as "exists")
    mark("deploy", "running");
    const deployed = await deployServicesAction(projectId, withJobs);
    if (!deployed.ok) return stop("deploy", deployed.error);
    mark("deploy", "done");

    // 3. Wait (up to ~6 minutes)
    mark("wait", "running");
    let ready = false;
    for (let i = 0; i < 120 && !ready; i++) {
      const res = await projectServicesAction(projectId);
      if (!res.ok) return stop("wait", res.error);
      const wanted = res.services.filter((s) => services.includes(s.type));
      const failed = wanted.find((s) => s.status === "failed");
      if (failed) return stop("wait", `${failed.type} failed${failed.error ? `: ${failed.error}` : ""}. Open the project on cloudhike.dev for details.`);
      ready = services.every((t) => wanted.some((s) => s.type === t && s.status === "ready"));
      if (!ready) {
        mark("wait", "running", wanted.map((s) => `${s.type}: ${s.status}`).join(" · ") || "Starting…");
        await sleep(3000);
      }
    }
    if (!ready) return stop("wait", "Still starting. Click Set up again in a minute; finished steps are skipped.");
    mark("wait", "done");

    // 4. Env
    mark("env", "running");
    const env = await saveCloudhikeEnvAction(projectId);
    if (!env.ok) return stop("env", env.error);
    mark("env", "done", `${env.written.length} values saved`);

    // 5. Tables
    mark("db", "running", "Running alembic upgrade app@head…");
    const pushed = await pushDatabaseAction();
    if (!pushed.ok) {
      setDbOutput("output" in pushed ? pushed.output : null);
      stop("db", pushed.error);
      await onChange();
      return;
    }
    mark("db", "done");
    setRunning(false);
    await onChange();
  }

  return (
    <StepCard
      number={2}
      title="Create the backend"
      description="Postgres for your data and Jobs for scheduled agent runs."
      done={configured && steps.every((s) => s.state === "done")}
      disabled={!status.connected}
    >
      {configured && !steps.length && (
        <p className="mb-4 flex items-center gap-2 rounded-xl bg-muted px-3 py-2 text-sm text-muted-foreground">
          <Server className="size-4 shrink-0" />
          .env.local already has a database. Run this again only to switch projects.
        </p>
      )}

      <div className="grid gap-4">
        <div className="grid gap-2">
          <Label htmlFor="project">Project</Label>
          <select
            id="project"
            value={choice}
            onChange={(e) => setChoice(e.target.value)}
            disabled={running || projects === null}
            className="h-10 w-full rounded-xl border border-input bg-transparent px-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
          >
            <option value={NEW_PROJECT}>+ New project</option>
            {projects?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          {status.connected && projects === null && !error && (
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3 animate-spin" /> Loading your projects…
            </p>
          )}
        </div>

        {choice === NEW_PROJECT && (
          <div className="grid gap-2">
            <Label htmlFor="project-name">Project name</Label>
            <Input
              id="project-name"
              value={name}
              maxLength={40}
              onChange={(e) => setName(e.target.value)}
              disabled={running}
              className="h-10 rounded-xl"
            />
          </div>
        )}

        <label className="flex items-start gap-2.5 text-sm">
          <input
            type="checkbox"
            checked={withJobs}
            onChange={(e) => setWithJobs(e.target.checked)}
            disabled={running}
            className="mt-0.5 size-4 accent-[var(--primary)]"
          />
          <span>
            <span className="font-medium">Background jobs</span>
            <span className="block text-muted-foreground">
              Runs long agent tasks and widget updates on a schedule.
            </span>
          </span>
        </label>

        <Button
          onClick={run}
          disabled={running || !status.connected || (choice === NEW_PROJECT && name.trim().length < 2)}
          className="h-11 w-full rounded-xl text-sm font-semibold sm:w-auto sm:px-6"
        >
          {running ? <Loader2 className="size-4 animate-spin" /> : <Server className="size-4" />}
          {running ? "Setting up…" : configured ? "Set up again" : "Set up backend"}
        </Button>

        {steps.length > 0 && (
          <ol className="grid gap-2 rounded-xl border bg-muted/30 p-3">
            {steps.map((s) => (
              <li key={s.key} className="flex items-start gap-2.5 text-sm">
                <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center">
                  {s.state === "done" && <Check className="size-4 text-emerald-600" />}
                  {s.state === "running" && <Loader2 className="size-4 animate-spin text-primary" />}
                  {s.state === "error" && <CircleAlert className="size-4 text-destructive" />}
                  {s.state === "idle" && <span className="size-2 rounded-full bg-muted-foreground/30" />}
                </span>
                <span className="min-w-0">
                  <span className={cn(s.state === "idle" && "text-muted-foreground")}>{s.label}</span>
                  {s.detail && (
                    <span className={cn("block text-xs", s.state === "error" ? "text-destructive" : "text-muted-foreground")}>
                      {s.detail}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ol>
        )}
        {dbOutput && (
          <pre className="max-h-48 overflow-auto rounded-xl bg-muted p-3 font-mono text-xs whitespace-pre-wrap">{dbOutput}</pre>
        )}
        <ErrorText>{error}</ErrorText>
      </div>
    </StepCard>
  );
}

/* ── 3. API keys ───────────────────────────────────────────── */

const KEY_FIELDS: {
  name: keyof ApiKeyInput & keyof SetupStatus["keys"];
  label: string;
  placeholder: string;
  help: string;
  href: string;
  type?: "url" | "text";
}[] = [
  {
    name: "OPENROUTER_API_KEY",
    label: "OpenRouter API key",
    placeholder: "sk-or-v1-…",
    help: "Runs the agents, web search and the cloud browser.",
    href: "https://openrouter.ai/keys",
  },
  {
    name: "OPENROUTER_MODEL",
    label: "OpenRouter model",
    placeholder: "anthropic/claude-sonnet-5.5",
    help: "Optional. Any model slug from OpenRouter. Leave blank to keep anthropic/claude-sonnet-5.5.",
    href: "https://openrouter.ai/models",
    type: "text",
  },
  {
    name: "BROWSERBASE_API_KEY",
    label: "Browserbase API key",
    placeholder: "bb_…",
    help: "Optional. Gives agents a cloud browser.",
    href: "https://www.browserbase.com/settings",
  },
  {
    name: "COMPOSIO_API_KEY",
    label: "Composio project key",
    placeholder: "ak_…",
    help: "Optional. Lets users connect Gmail, Slack, Notion and 20+ apps. Use a project key (ak_), not ck_.",
    href: "https://platform.composio.dev",
  },
  {
    name: "JOBS_TARGET_URL",
    label: "Public URL for jobs",
    placeholder: "https://your-tunnel.example.com",
    help: "Optional. Jobs can't reach localhost; set a tunnel URL to test scheduled runs locally.",
    href: "https://cloudhike.dev/docs/md/jobs",
    type: "url",
  },
];

function ApiKeysStep({ status, onChange }: { status: SetupStatus; onChange: () => Promise<void> }) {
  const [values, setValues] = useState<ApiKeyInput>({});
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [pending, start] = useTransition();

  const aiKeyMissing = !status.keys.OPENROUTER_API_KEY && !values.OPENROUTER_API_KEY?.trim() ? "OPENROUTER_API_KEY" : null;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    start(async () => {
      setError(null);
      setSaved(null);
      const res = await saveApiKeysAction(values);
      if (!res.ok) return setError(res.error);
      setValues({});
      setSaved(res.saved.length ? `Saved ${res.saved.length} value${res.saved.length === 1 ? "" : "s"} to .env.local.` : "Nothing new to save.");
      await onChange();
    });
  };

  return (
    <StepCard
      number={3}
      title="Add your API keys"
      description="Saved to .env.local on this machine. Leave a field blank to keep what's there."
      done={!aiKeyMissing && status.keys.OPENROUTER_API_KEY}
    >
      <form onSubmit={submit} className="grid gap-4">
        {KEY_FIELDS.map((field) => {
          const isSet = status.keys[field.name];
          return (
            <div key={field.name} className="grid gap-1.5">
              <div className="flex items-center justify-between gap-2">
                <Label htmlFor={field.name}>{field.label}</Label>
                {isSet ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                    <Check className="size-3" /> Saved
                  </span>
                ) : (
                  <a
                    href={field.href}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-0.5 text-xs font-medium text-primary hover:underline"
                  >
                    {field.type === "text" ? "Browse" : "Get one"} <ExternalLink className="size-3" />
                  </a>
                )}
              </div>
              <Input
                id={field.name}
                type={field.type === "url" ? "url" : field.type === "text" ? "text" : "password"}
                autoComplete="off"
                placeholder={isSet ? "Saved. Leave blank to keep it" : field.placeholder}
                value={values[field.name] ?? ""}
                onChange={(e) => setValues((v) => ({ ...v, [field.name]: e.target.value }))}
                className="h-10 rounded-xl font-mono"
              />
              <p className="text-xs text-muted-foreground">{field.help}</p>
            </div>
          );
        })}

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={pending} className="h-11 rounded-xl px-6 text-sm font-semibold">
            {pending ? <Loader2 className="size-4 animate-spin" /> : <KeyRound className="size-4" />}
            Save keys
          </Button>
          {saved && <span className="text-sm text-emerald-700 dark:text-emerald-300">{saved}</span>}
          {!saved && aiKeyMissing && (
            <span className="text-sm text-muted-foreground">{aiKeyMissing} is needed for agents to reply.</span>
          )}
        </div>
        <ErrorText>{error}</ErrorText>
      </form>
    </StepCard>
  );
}

/* ── 4. First admin ────────────────────────────────────────── */

function AdminStep({ onChange }: { onChange: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    start(async () => {
      setError(null);
      const res = await createFirstAdminAction({ name, email, password });
      if (!res.ok) return setError(res.error);
      setPassword("");
      await onChange();
    });
  };

  return (
    <StepCard
      number={4}
      title="Create the first admin"
      description="Nobody can register on their own. This account can add everyone else from the Users page."
    >
      <form onSubmit={submit} className="grid gap-4">
        <div className="grid gap-1.5">
          <Label htmlFor="admin-name">Name</Label>
          <Input
            id="admin-name"
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="h-10 rounded-xl"
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="admin-email">Email</Label>
          <Input
            id="admin-email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="h-10 rounded-xl"
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="admin-password">Password</Label>
          <Input
            id="admin-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="h-10 rounded-xl"
          />
          <p className="text-xs text-muted-foreground">Use 8 to 128 characters.</p>
        </div>
        <div>
          <Button
            type="submit"
            disabled={pending || !name.trim() || !email.trim() || !password}
            className="h-11 rounded-xl px-6 text-sm font-semibold"
          >
            {pending ? <Loader2 className="size-4 animate-spin" /> : <UserPlus className="size-4" />}
            Create admin
          </Button>
        </div>
        <ErrorText>{error}</ErrorText>
      </form>
    </StepCard>
  );
}

/* ── 5. Finish ─────────────────────────────────────────────── */

function FinishStep({ ready, status }: { ready: boolean; status: SetupStatus }) {
  return (
    <StepCard
      number={5}
      title={`Open ${APP_NAME}`}
      description="Sign in and create your first dashboard."
      done={false}
      disabled={!ready}
    >
      <ul className="mb-4 grid gap-1.5 text-sm text-muted-foreground">
        {!status.keys.OPENROUTER_API_KEY && <li>• Agents won&apos;t reply until you add an OpenRouter key in step 3.</li>}
        <li>• You can come back to this page any time at /setup while running npm run dev.</li>
      </ul>
      <a href="/sign-in" className={cn(buttonVariants(), "h-11 rounded-xl px-6 text-sm font-semibold")}>
        Sign in <ArrowRight className="size-4" />
      </a>
    </StepCard>
  );
}
