import type { Metadata } from "next";
import { formatDistanceToNow } from "date-fns";
import { AddUserDialog } from "@/components/settings/add-user-dialog";
import { UsersTable, type UserRow } from "@/components/settings/users-table";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { expectOk, tryApi } from "@/lib/api/client";
import { listUsers } from "@/lib/api/users";
import { requireAdmin, requireApiAuth } from "@/lib/session";

export const metadata: Metadata = { title: "Users · Settings" };

export default async function UsersPage() {
  const admin = await requireAdmin();
  const auth = await requireApiAuth();
  const loaded = await tryApi(async () => expectOk(await listUsers(auth)));
  if (!loaded.ok) return <ServiceUnavailable message={loaded.message} />;

  const list: UserRow[] = loaded.value.map((user) => ({
    id: user.id,
    name: user.name,
    email: user.email,
    role: user.role,
    disabled: user.disabled,
    mustChangePassword: user.mustChangePassword,
    lastSignIn: user.lastSignInAt ? formatDistanceToNow(new Date(user.lastSignInAt), { addSuffix: true }) : "Never",
  }));

  return (
    <section aria-labelledby="users-heading" className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-1">
          <h2 id="users-heading" className="text-base font-semibold">
            Users
          </h2>
          <p className="text-sm text-muted-foreground">People who can sign in to this workspace.</p>
        </div>
        <AddUserDialog />
      </div>
      <UsersTable users={list} currentUserId={admin.id} />
    </section>
  );
}
