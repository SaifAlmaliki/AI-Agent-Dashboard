"use client";

import { useActionState } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import { signInAction, type AuthFormState } from "@/app/(auth)/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Props = {
  noAccountsYet: boolean;
};

export function AuthForm({ noAccountsYet }: Props) {
  const [state, formAction, pending] = useActionState<AuthFormState, FormData>(signInAction, {});

  const inputClass = "h-11 rounded-xl bg-muted/40 px-3.5 text-sm focus-visible:bg-background";

  return (
    <div className="w-full max-w-[400px]">
      <div className="mb-8">
        <h1 className="text-3xl font-bold">Welcome back</h1>
        <p className="mt-2 text-muted-foreground">Sign in to pick up where your agents left off.</p>
      </div>

      <div className="grid gap-6">
        {noAccountsYet && (
          <p className="rounded-xl border border-primary/20 bg-accent px-3.5 py-2.5 text-sm text-accent-foreground">
            No admin yet. Run{" "}
            <code className="font-mono font-semibold">
              docker compose exec rca-api python -m rca.cli create-admin --email … --name …
            </code>{" "}
            (it prints a password).
          </p>
        )}

        <form action={formAction} className="grid gap-4">
          <div className="grid gap-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              defaultValue={state.email}
              className={inputClass}
              required
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              placeholder="••••••••"
              className={inputClass}
              required
            />
          </div>

          {state.error && (
            <p
              role="alert"
              className="rounded-xl border border-destructive/20 bg-destructive/5 px-3.5 py-2.5 text-sm text-destructive"
            >
              {state.error}
            </p>
          )}

          <Button
            type="submit"
            className="mt-1 h-11 w-full rounded-xl text-sm font-semibold shadow-lg shadow-primary/25"
            disabled={pending}
          >
            {pending && <Loader2 className="animate-spin" />}
            Sign in
            {!pending && <ArrowRight />}
          </Button>
        </form>

        <p className="text-center text-sm text-muted-foreground">
          Accounts are created by your administrator.
        </p>
      </div>
    </div>
  );
}
