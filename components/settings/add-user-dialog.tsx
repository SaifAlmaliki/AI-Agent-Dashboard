"use client";

import { useState, useTransition } from "react";
import { Check, Copy, Loader2, Plus } from "lucide-react";
import {
  addUserAction,
  generatePasswordAction,
  resetPasswordAction,
} from "@/app/dashboard/(workspace)/settings/users/actions";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { UNREACHABLE_MESSAGE } from "@/lib/api/messages";
import { ROLES, ROLE_LABELS, type Role } from "@/lib/api/roles";

function PasswordField({
  value,
  onChange,
  onError,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  onError: (message: string | null) => void;
  disabled: boolean;
}) {
  const [generating, startGenerating] = useTransition();
  return (
    <div className="grid gap-2">
      <Label htmlFor="user-password">Temporary password</Label>
      <div className="flex gap-2">
        <Input
          id="user-password"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          autoComplete="off"
          spellCheck={false}
          minLength={8}
          maxLength={128}
          className="font-mono"
          required
        />
        <Button
          type="button"
          variant="outline"
          disabled={disabled || generating}
          onClick={() =>
            startGenerating(async () => {
              const generated = await generatePasswordAction();
              onError(generated ? null : UNREACHABLE_MESSAGE);
              if (generated) onChange(generated);
            })
          }
        >
          {generating && <Loader2 className="animate-spin" />}
          Generate
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        They must change it the first time they sign in.
      </p>
    </div>
  );
}

function ShownOnce({ password, onDone }: { password: string; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }
  return (
    <>
      <div className="grid gap-2">
        <Label htmlFor="shown-password">Temporary password</Label>
        <div className="flex gap-2">
          <Input id="shown-password" value={password} readOnly className="font-mono" onFocus={(event) => event.target.select()} />
          <Button type="button" variant="outline" onClick={copy}>
            {copied ? <Check /> : <Copy />}
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">
          This is the only time it's shown. Share it with them privately.
        </p>
      </div>
      <DialogFooter>
        <Button type="button" onClick={onDone}>
          Done
        </Button>
      </DialogFooter>
    </>
  );
}

function ErrorMessage({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-xl border border-destructive/20 bg-destructive/5 px-3.5 py-2.5 text-sm text-destructive">
      {message}
    </p>
  );
}

export function AddUserDialog() {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("operator");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function onOpenChange(next: boolean) {
    setOpen(next);
    if (!next) {
      setName("");
      setEmail("");
      setRole("operator");
      setPassword("");
      setError(null);
      setCreated(null);
    }
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    startTransition(async () => {
      const result = await addUserAction({ name, email, role, password });
      if (result.ok) setCreated(result.password ?? password);
      else setError(result.error);
    });
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger render={<Button />}>
        <Plus />
        Add user
      </DialogTrigger>
      <DialogContent>
        {created !== null ? (
          <>
            <DialogHeader>
              <DialogTitle>User added</DialogTitle>
              <DialogDescription>{name.trim()} can sign in with this password.</DialogDescription>
            </DialogHeader>
            <ShownOnce password={created} onDone={() => onOpenChange(false)} />
          </>
        ) : (
          <form onSubmit={submit} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>Add user</DialogTitle>
              <DialogDescription>They sign in with this email and a temporary password.</DialogDescription>
            </DialogHeader>
            <div className="grid gap-2">
              <Label htmlFor="user-name">Name</Label>
              <Input id="user-name" value={name} onChange={(event) => setName(event.target.value)} autoComplete="off" required />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="user-email">Email</Label>
              <Input id="user-email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="off" required />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="user-role">Role</Label>
              <NativeSelect id="user-role" className="w-full" value={role} onChange={(event) => setRole(event.target.value as Role)}>
                {ROLES.map((value) => (
                  <NativeSelectOption key={value} value={value}>
                    {ROLE_LABELS[value]}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <PasswordField value={password} onChange={setPassword} onError={setError} disabled={pending} />
            {error && <ErrorMessage message={error} />}
            <DialogFooter>
              <Button type="submit" disabled={pending}>
                {pending && <Loader2 className="animate-spin" />}
                Add user
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function ResetPasswordDialog({
  user,
  onClose,
}: {
  user: { id: string; name: string } | null;
  onClose: () => void;
}) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function onOpenChange(next: boolean) {
    if (next) return;
    onClose();
    setPassword("");
    setError(null);
    setDone(null);
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!user) return;
    setError(null);
    startTransition(async () => {
      const result = await resetPasswordAction(user.id, password);
      if (result.ok) setDone(result.password ?? password);
      else setError(result.error);
    });
  }

  return (
    <Dialog open={user !== null} onOpenChange={onOpenChange}>
      <DialogContent>
        {done !== null ? (
          <>
            <DialogHeader>
              <DialogTitle>Password reset</DialogTitle>
              <DialogDescription>{user?.name} was signed out and must change it when they sign in.</DialogDescription>
            </DialogHeader>
            <ShownOnce password={done} onDone={() => onOpenChange(false)} />
          </>
        ) : (
          <form onSubmit={submit} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>Reset password{user ? ` for ${user.name}` : ""}</DialogTitle>
              <DialogDescription>This signs them out everywhere.</DialogDescription>
            </DialogHeader>
            <PasswordField value={password} onChange={setPassword} onError={setError} disabled={pending} />
            {error && <ErrorMessage message={error} />}
            <DialogFooter>
              <Button type="submit" disabled={pending}>
                {pending && <Loader2 className="animate-spin" />}
                Reset password
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
