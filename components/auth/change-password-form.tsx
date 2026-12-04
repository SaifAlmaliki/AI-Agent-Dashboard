"use client";

import { useActionState } from "react";
import { Loader2 } from "lucide-react";
import { changePasswordAction, type ChangePasswordState } from "@/app/change-password/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Props = { from: "forced" | "settings" };

export function ChangePasswordForm({ from }: Props) {
  const [state, formAction, pending] = useActionState<ChangePasswordState, FormData>(
    changePasswordAction,
    {},
  );

  const inputClass = "h-11 rounded-xl bg-muted/40 px-3.5 text-sm focus-visible:bg-background";

  return (
    <form action={formAction} className="grid gap-4">
      <input type="hidden" name="from" value={from} />
      <div className="grid gap-2">
        <Label htmlFor="current">Current password</Label>
        <Input
          id="current"
          name="current"
          type="password"
          autoComplete="current-password"
          className={inputClass}
          required
        />
      </div>
      <div className="grid gap-2">
        <Label htmlFor="next">New password</Label>
        <Input
          id="next"
          name="next"
          type="password"
          autoComplete="new-password"
          minLength={8}
          maxLength={128}
          className={inputClass}
          required
        />
      </div>
      <div className="grid gap-2">
        <Label htmlFor="confirm">Confirm new password</Label>
        <Input
          id="confirm"
          name="confirm"
          type="password"
          autoComplete="new-password"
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
      {state.message && (
        <p
          role="status"
          className="rounded-xl border border-primary/20 bg-accent px-3.5 py-2.5 text-sm text-accent-foreground"
        >
          {state.message}
        </p>
      )}

      <Button
        type="submit"
        className="mt-1 h-11 w-full rounded-xl text-sm font-semibold shadow-lg shadow-primary/25"
        disabled={pending}
      >
        {pending && <Loader2 className="animate-spin" />}
        Change password
      </Button>
    </form>
  );
}
