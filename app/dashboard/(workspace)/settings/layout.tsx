import { SettingsNav } from "@/components/settings/settings-nav";
import { requireUser } from "@/lib/session";

/** Settings shell: heading and the section tabs. */
export default async function SettingsLayout({ children }: { children: React.ReactNode }) {
  const user = await requireUser();
  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6 lg:py-8">
      <div className="mb-6 grid gap-4 border-b">
        <div className="grid gap-1">
          <h1 className="font-heading text-2xl font-bold tracking-tight">Settings</h1>
          <p className="text-sm text-muted-foreground">Your usage, your account and, for admins, the people who can sign in.</p>
        </div>
        <SettingsNav isAdmin={user.permissions.includes("users.manage")} />
      </div>
      {children}
    </div>
  );
}
