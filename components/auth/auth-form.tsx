"use client";

import Link from "next/link";
import { useActionState } from "react";
import { ArrowRight, Github, Loader2 } from "lucide-react";
import { signInAction, signUpAction, type AuthFormState } from "@/app/(auth)/actions";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

type Props = {
  mode: "sign-in" | "sign-up";
  googleUrl: string;
  githubUrl: string;
  initialError?: string;
};

function GoogleIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...props}>
      <path fill="#4285F4" d="M23.52 12.27c0-.85-.08-1.67-.22-2.45H12v4.64h6.46a5.52 5.52 0 0 1-2.4 3.62v3h3.88c2.27-2.09 3.58-5.17 3.58-8.81Z" />
      <path fill="#34A853" d="M12 24c3.24 0 5.96-1.07 7.94-2.91l-3.88-3.01c-1.07.72-2.45 1.15-4.06 1.15-3.13 0-5.78-2.11-6.72-4.95H1.27v3.11A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.28 14.28A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.38-2.28V6.61H1.27a12 12 0 0 0 0 10.78l4.01-3.11Z" />
      <path fill="#EA4335" d="M12 4.77c1.76 0 3.34.61 4.59 1.8l3.44-3.44A11.97 11.97 0 0 0 12 0 12 12 0 0 0 1.27 6.61l4.01 3.11C6.22 6.88 8.87 4.77 12 4.77Z" />
    </svg>
  );
}

export function AuthForm({ mode, googleUrl, githubUrl, initialError }: Props) {
  const isSignUp = mode === "sign-up";
  const [state, formAction, pending] = useActionState<AuthFormState, FormData>(
    isSignUp ? signUpAction : signInAction,
    { error: initialError },
  );

  const socialClass = cn(
    buttonVariants({ variant: "outline" }),
    "h-11 flex-1 rounded-xl text-sm font-semibold shadow-xs",
  );
  const inputClass = "h-11 rounded-xl bg-muted/40 px-3.5 text-sm focus-visible:bg-background";

  return (
    <div className="w-full max-w-[400px]">
      <div className="mb-8">
        <h1 className="text-3xl font-bold">{isSignUp ? "Create your account" : "Welcome back"}</h1>
        <p className="mt-2 text-muted-foreground">
          {isSignUp
            ? "Start building with AI agents in minutes."
            : "Sign in to pick up where your agents left off."}
        </p>
      </div>

      <div className="grid gap-6">
        <div className="flex gap-3">
          <a href={googleUrl} className={socialClass}>
            <GoogleIcon className="size-4" />
            Google
          </a>
          <a href={githubUrl} className={socialClass}>
            <Github />
            GitHub
          </a>
        </div>

        <div className="flex items-center gap-3 text-xs font-medium text-muted-foreground">
          <span className="h-px flex-1 bg-border" />
          or continue with email
          <span className="h-px flex-1 bg-border" />
        </div>

        <form action={formAction} className="grid gap-4">
          {isSignUp && (
            <div className="grid gap-2">
              <Label htmlFor="name">Full name</Label>
              <Input
                id="name"
                name="name"
                autoComplete="name"
                placeholder="Ada Lovelace"
                defaultValue={state.name}
                className={inputClass}
                required
              />
            </div>
          )}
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
              autoComplete={isSignUp ? "new-password" : "current-password"}
              placeholder={isSignUp ? "At least 8 characters" : "••••••••"}
              minLength={isSignUp ? 8 : undefined}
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
            <p className="rounded-xl border border-primary/20 bg-accent px-3.5 py-2.5 text-sm text-accent-foreground">
              {state.message}
            </p>
          )}

          <Button
            type="submit"
            className="mt-1 h-11 w-full rounded-xl text-sm font-semibold shadow-lg shadow-primary/25"
            disabled={pending}
          >
            {pending && <Loader2 className="animate-spin" />}
            {isSignUp ? "Create account" : "Sign in"}
            {!pending && <ArrowRight />}
          </Button>
        </form>

        <p className="text-center text-sm text-muted-foreground">
          {isSignUp ? "Already have an account? " : "Don't have an account? "}
          <Link
            href={isSignUp ? "/sign-in" : "/sign-up"}
            className="font-semibold text-primary underline-offset-4 hover:underline"
          >
            {isSignUp ? "Sign in" : "Sign up for free"}
          </Link>
        </p>
      </div>
    </div>
  );
}
