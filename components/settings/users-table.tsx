"use client";

import { useState, useTransition } from "react";
import { KeyRound, MoreHorizontal, ShieldCheck, ShieldOff, Trash2, UserCheck, UserX, Wrench } from "lucide-react";
import {
  deleteUserAction,
  setDisabledAction,
  setRoleAction,
  type UserActionResult,
} from "@/app/dashboard/(workspace)/settings/users/actions";
import { ResetPasswordDialog } from "@/components/settings/add-user-dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Toaster, toast } from "@/components/ui/toast";
import { ROLES, ROLE_LABELS, type Role } from "@/lib/api/roles";

export type UserRow = {
  id: string;
  name: string;
  email: string;
  role: Role;
  disabled: boolean;
  mustChangePassword: boolean;
  lastSignIn: string;
};

function RoleIcon({ role }: { role: Role }) {
  if (role === "admin") return <ShieldCheck />;
  return role === "engineer" ? <Wrench /> : <ShieldOff />;
}

function StatusBadge({ user }: { user: UserRow }) {
  if (user.disabled) return <Badge variant="destructive">Disabled</Badge>;
  if (user.mustChangePassword) return <Badge variant="secondary">Must change password</Badge>;
  return <Badge variant="outline">Active</Badge>;
}

export function UsersTable({ users, currentUserId }: { users: UserRow[]; currentUserId: string }) {
  const [resetting, setResetting] = useState<UserRow | null>(null);
  const [deleting, setDeleting] = useState<UserRow | null>(null);
  const [, startTransition] = useTransition();

  function run(task: () => Promise<UserActionResult>, success?: string) {
    startTransition(async () => {
      const result = await task();
      if (!result.ok) {
        toast.add({ title: result.error, type: "error" });
        return;
      }
      for (const warning of result.warnings ?? []) toast.add({ title: warning, type: "warning" });
      if (success) toast.add({ title: success, type: "success" });
    });
  }

  return (
    <>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Name</TableHead>
            <TableHead>Email</TableHead>
            <TableHead>Role</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Last sign-in</TableHead>
            <TableHead className="w-10">
              <span className="sr-only">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {users.map((user) => {
            const isSelf = user.id === currentUserId;
            return (
              <TableRow key={user.id}>
                <TableCell className="font-medium">
                  {user.name}
                  {isSelf && <span className="ml-2 text-xs font-normal text-muted-foreground">You</span>}
                </TableCell>
                <TableCell>{user.email}</TableCell>
                <TableCell>{ROLE_LABELS[user.role]}</TableCell>
                <TableCell>
                  <StatusBadge user={user} />
                </TableCell>
                <TableCell className="text-muted-foreground">{user.lastSignIn}</TableCell>
                <TableCell>
                  {!isSelf && (
                    <DropdownMenu>
                      <DropdownMenuTrigger
                        aria-label={`Actions for ${user.name}`}
                        className="flex size-7 items-center justify-center rounded-lg text-muted-foreground outline-none transition-colors hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <MoreHorizontal className="size-4" />
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" className="w-48">
                        <DropdownMenuItem onClick={() => setResetting(user)}>
                          <KeyRound />
                          Reset password
                        </DropdownMenuItem>
                        {ROLES.filter((role) => role !== user.role).map((role) => (
                          <DropdownMenuItem
                            key={role}
                            onClick={() => run(() => setRoleAction(user.id, role), `${user.name} is now an ${role}.`)}
                          >
                            <RoleIcon role={role} />
                            Make {ROLE_LABELS[role].toLowerCase()}
                          </DropdownMenuItem>
                        ))}
                        {user.disabled ? (
                          <DropdownMenuItem onClick={() => run(() => setDisabledAction(user.id, false), `${user.name} can sign in again.`)}>
                            <UserCheck />
                            Enable
                          </DropdownMenuItem>
                        ) : (
                          <DropdownMenuItem onClick={() => run(() => setDisabledAction(user.id, true), `${user.name} was disabled and signed out.`)}>
                            <UserX />
                            Disable
                          </DropdownMenuItem>
                        )}
                        <DropdownMenuSeparator />
                        <DropdownMenuItem variant="destructive" onClick={() => setDeleting(user)}>
                          <Trash2 />
                          Delete
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  )}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>

      <ResetPasswordDialog user={resetting} onClose={() => setResetting(null)} />

      <AlertDialog open={deleting !== null} onOpenChange={(open) => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete user?</AlertDialogTitle>
            <AlertDialogDescription>
              {`Delete ${deleting?.name ?? ""}? Their dashboards, agents, widgets, app connections and saved browser logins are deleted too. This can't be undone.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                const target = deleting;
                if (target) run(() => deleteUserAction(target.id), `${target.name} was deleted.`);
              }}
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <Toaster />
    </>
  );
}
