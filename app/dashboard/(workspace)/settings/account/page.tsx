import type { Metadata } from "next";
import { ChangePasswordForm } from "@/components/auth/change-password-form";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Account · Settings" };

export default async function AccountPage() {
  const user = await requireUser();

  return (
    <div className="grid max-w-md gap-8">
      <section aria-labelledby="profile-heading" className="grid gap-3">
        <h2 id="profile-heading" className="text-base font-semibold">
          Account
        </h2>
        <dl className="grid gap-3 rounded-2xl border bg-card p-4 text-sm sm:p-5">
          <div className="grid gap-0.5">
            <dt className="text-xs font-medium text-muted-foreground">Name</dt>
            <dd>{user.name}</dd>
          </div>
          <div className="grid gap-0.5">
            <dt className="text-xs font-medium text-muted-foreground">Email</dt>
            <dd>{user.email}</dd>
          </div>
        </dl>
      </section>

      <section aria-labelledby="password-heading" className="grid gap-3">
        <div className="grid gap-1">
          <h2 id="password-heading" className="text-base font-semibold">
            Password
          </h2>
          <p className="text-sm text-muted-foreground">
            Changing it signs you out of every other device.
          </p>
        </div>
        <ChangePasswordForm from="settings" />
      </section>
    </div>
  );
}
