import { SettingsNav } from "@/components/settings/settings-nav";

/** Settings shell: heading and section tabs (Usage, Plan & pricing). */
export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6 lg:py-8">
      <div className="mb-6 grid gap-4 border-b">
        <div className="grid gap-1">
          <h1 className="font-heading text-2xl font-bold tracking-tight">Settings</h1>
          <p className="text-sm text-muted-foreground">See how much your agents use, and what your plan includes.</p>
        </div>
        <SettingsNav />
      </div>
      {children}
    </div>
  );
}
