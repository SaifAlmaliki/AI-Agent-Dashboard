import { redirect } from "next/navigation";
import { Bot, CheckCircle2 } from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { getSessionAllowingPasswordChange } from "@/lib/session";
import { isAppConfigured } from "@/lib/setup/status";

// These pages read the session and the database per request. Prerendering them at build
// time would query the database, which is not available on the build machine.
export const dynamic = "force-dynamic";

export default async function AuthLayout({ children }: { children: React.ReactNode }) {
  if (!isAppConfigured()) redirect("/");
  // Already signed in → straight to the dashboard.
  const session = await getSessionAllowingPasswordChange();
  if (session) redirect(session.user.mustChangePassword ? "/change-password" : "/dashboard");

  return (
    <main className="grid min-h-svh bg-background lg:grid-cols-[1fr_1.05fr]">
      {/* Form column */}
      <div className="relative flex flex-col px-6 py-8 sm:px-12">
        <Logo />
        <div className="flex flex-1 items-center justify-center py-10">{children}</div>
        <p className="text-center text-xs text-muted-foreground lg:text-left">
          By continuing you agree to our Terms and Privacy Policy.
        </p>
      </div>

      {/* Showcase column */}
      <aside className="relative m-3 hidden overflow-hidden rounded-[2rem] bg-gradient-to-br from-blue-600 via-blue-700 to-indigo-800 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute -top-32 -right-32 size-96 rounded-full bg-sky-300/25 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-40 -left-20 size-96 rounded-full bg-indigo-400/30 blur-3xl" />
        <div className="pointer-events-none absolute inset-0 [background-image:radial-gradient(rgb(255_255_255/0.12)_1px,transparent_1px)] [background-size:22px_22px]" />

        <div className="relative">
          <span className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold ring-1 ring-white/20 backdrop-blur">
            <span className="size-1.5 animate-pulse rounded-full bg-emerald-300" />
            12 agents running right now
          </span>
          <h2 className="mt-6 max-w-md text-4xl font-bold leading-tight">
            Your AI teammates are ready when you are.
          </h2>
          <p className="mt-4 max-w-md text-blue-100">
            Launch agents, watch every step live and stay in control, all from one place.
          </p>
        </div>

        {/* Floating preview cards */}
        <div className="relative mx-auto w-full max-w-md">
          <div className="rounded-3xl bg-white/95 p-5 text-slate-900 shadow-2xl shadow-blue-950/40">
            <div className="flex items-center gap-3">
              <span className="flex size-10 items-center justify-center rounded-xl bg-blue-100 text-blue-700">
                <Bot className="size-5" />
              </span>
              <div className="flex-1">
                <p className="text-sm font-semibold">Research agent</p>
                <p className="text-xs text-slate-500">Summarising 24 sources…</p>
              </div>
              <span className="text-xs font-bold text-blue-700">72%</span>
            </div>
            <div className="mt-4 h-2 overflow-hidden rounded-full bg-blue-100">
              <div className="h-full w-[72%] rounded-full bg-gradient-to-r from-blue-500 to-blue-700" />
            </div>
            <ul className="mt-4 grid gap-2 text-xs text-slate-600">
              {["Searched the web", "Extracted key findings", "Drafting report"].map((s, i) => (
                <li key={s} className="flex items-center gap-2">
                  <CheckCircle2 className={i < 2 ? "size-4 text-blue-600" : "size-4 text-slate-300"} />
                  {s}
                </li>
              ))}
            </ul>
          </div>
          <div className="absolute -right-4 -bottom-8 rounded-2xl bg-white p-3.5 text-slate-900 shadow-xl shadow-blue-950/30">
            <p className="text-[11px] font-medium text-slate-500">Tasks this week</p>
            <p className="text-xl font-bold">1,284</p>
          </div>
        </div>

        <ul className="relative grid max-w-md gap-3 text-sm text-blue-50">
          {[
            "Accounts managed by your team's admin",
            "Live traces for every agent run",
            "Human approvals where it matters",
          ].map((t) => (
            <li key={t} className="flex items-center gap-2.5">
              <span className="flex size-6 items-center justify-center rounded-full bg-white/15 ring-1 ring-white/20">
                <CheckCircle2 className="size-3.5" />
              </span>
              {t}
            </li>
          ))}
        </ul>
      </aside>
    </main>
  );
}
