import { APP_NAME, Logo } from "@/components/brand/logo";
import { SetupWizard } from "@/components/setup/setup-wizard";
import { connectApp, getSetupToken } from "@/lib/setup/cloudhike-api";
import { canRunSetup, hasActiveAdmin, readSetupStatus } from "@/lib/setup/status";

/** First-run setup: shown on the home page until the database is configured, and at /setup in dev. */
export async function SetupScreen({ notice }: { notice?: string }) {
  const allowed = await canRunSetup();

  return (
    <div className="relative min-h-svh overflow-x-clip bg-background">
      <div className="pointer-events-none absolute -top-48 left-1/2 h-[520px] w-[900px] -translate-x-1/2 rounded-full bg-gradient-to-b from-blue-500/15 via-sky-400/10 to-transparent blur-3xl" />
      <header className="relative z-10 mx-auto flex min-h-16 max-w-6xl items-center px-4 py-2 sm:px-6">
        <Logo />
      </header>
      <main className="relative z-10">
        {allowed ? (
          <SetupWizard
            initial={readSetupStatus(Boolean(await getSetupToken()), Boolean(connectApp()), await hasActiveAdmin())}
            notice={notice}
          />
        ) : (
          <ManualSetup />
        )}
      </main>
    </div>
  );
}

/** Production builds, or a dev server opened from another machine: setup can't write files, so explain the steps. */
function ManualSetup() {
  return (
    <div className="mx-auto max-w-xl px-4 py-16">
      <h1 className="text-3xl font-bold tracking-tight">This copy of {APP_NAME} isn&apos;t set up yet</h1>
      <p className="mt-3 text-muted-foreground">
        The database connection is missing. Run the app locally with{" "}
        <code className="font-mono text-sm">npm run dev</code> and open{" "}
        <code className="font-mono text-sm">http://localhost:3000</code> to set it up in a few clicks, or set the
        variables yourself:
      </p>
      <ol className="mt-6 grid gap-3 text-sm">
        <li className="rounded-xl border bg-card p-4">
          <span className="font-semibold">1.</span> Create a project on{" "}
          <a href="https://cloudhike.dev" target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">
            cloudhike.dev
          </a>{" "}
          and deploy Postgres and Jobs.
        </li>
        <li className="rounded-xl border bg-card p-4">
          <span className="font-semibold">2.</span> Copy its Environment tab into your host&apos;s environment variables
          (see <code className="font-mono text-xs">.env.example</code> for the rest), then create the tables: run{" "}
          <code className="font-mono text-xs">npm run db:migrate</code> on the local Docker stack, or{" "}
          <code className="font-mono text-xs">uv run alembic upgrade app@head</code> in{" "}
          <code className="font-mono text-xs">services/rca-service</code> on hosted Postgres.
        </li>
        <li className="rounded-xl border bg-card p-4">
          <span className="font-semibold">3.</span> Restart the app.
        </li>
      </ol>
    </div>
  );
}
