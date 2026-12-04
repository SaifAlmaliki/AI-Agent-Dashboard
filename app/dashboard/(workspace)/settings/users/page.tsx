import type { Metadata } from "next";
import { formatDistanceToNow } from "date-fns";
import { asc } from "drizzle-orm";
import { AddUserDialog } from "@/components/settings/add-user-dialog";
import { UsersTable, type UserRow } from "@/components/settings/users-table";
import { db, users } from "@/db";
import { requireAdmin } from "@/lib/session";

export const metadata: Metadata = { title: "Users · Settings" };

export default async function UsersPage() {
  const admin = await requireAdmin();
  const rows = await db
    .select({
      id: users.id,
      name: users.name,
      email: users.email,
      role: users.role,
      disabledAt: users.disabledAt,
      mustChangePassword: users.mustChangePassword,
      lastSignInAt: users.lastSignInAt,
    })
    .from(users)
    .orderBy(asc(users.createdAt));

  const list: UserRow[] = rows.map((row) => ({
    id: row.id,
    name: row.name,
    email: row.email,
    role: row.role,
    disabled: row.disabledAt !== null,
    mustChangePassword: row.mustChangePassword,
    lastSignIn: row.lastSignInAt ? formatDistanceToNow(row.lastSignInAt, { addSuffix: true }) : "Never",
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
