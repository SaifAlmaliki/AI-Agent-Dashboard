import { APP_NAME, Logo } from "@/components/brand/logo";

/** Shown instead of the app while RCA_API_URL is missing: nothing works without the API. */
export function NotConfigured() {
  return (
    <div className="relative min-h-svh overflow-x-clip bg-background">
      <header className="relative z-10 mx-auto flex min-h-16 max-w-6xl items-center px-4 py-2 sm:px-6">
        <Logo />
      </header>
      <main className="mx-auto max-w-xl px-4 py-16">
        <h1 className="text-3xl font-bold tracking-tight">This copy of {APP_NAME} isn&apos;t set up yet</h1>
        <p className="mt-3 text-muted-foreground">
          Set <code className="font-mono text-sm">RCA_API_URL</code> to the API address and restart.
        </p>
      </main>
    </div>
  );
}
