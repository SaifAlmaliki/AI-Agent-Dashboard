import { ArrowUpRight, Check, Globe, LayoutDashboard, Mail, Plus, Send, Sparkles } from "lucide-react";
import { AgentAvatar } from "@/components/dashboard/agent-avatar";
import { APP_DOMAIN, LogoMark, LogoText } from "@/components/brand/logo";
import { cn } from "@/lib/utils";

const agents = [
  { name: "Sales Owl", avatar: "owl", color: "blue", active: true },
  { name: "Inbox Bunny", avatar: "bunny", color: "rose" },
  { name: "Growth Cat", avatar: "cat", color: "violet" },
  { name: "Ops Bot", avatar: "bot", color: "emerald" },
];

const bars = [38, 52, 44, 61, 57, 72, 66, 84, 78, 92, 88, 100];

/** Static mock of the dashboard for the landing hero. Decorative only. */
export function ProductPreview() {
  return (
    <div className="relative" aria-hidden>
      <div className="overflow-hidden rounded-[1.75rem] border bg-card/80 shadow-2xl shadow-blue-900/15 ring-1 ring-black/5 backdrop-blur">
        {/* Window chrome */}
        <div className="flex items-center gap-2 border-b bg-muted/40 px-4 py-3">
          <span className="size-3 rounded-full bg-red-400/80" />
          <span className="size-3 rounded-full bg-amber-400/80" />
          <span className="size-3 rounded-full bg-emerald-400/80" />
          <div className="mx-auto hidden w-64 items-center justify-center gap-1.5 rounded-md bg-background/80 py-1 text-[11px] text-muted-foreground sm:flex">
            <Globe className="size-3" /> {APP_DOMAIN}/dashboard
          </div>
        </div>

        <div className="grid md:grid-cols-[200px_1fr]">
          {/* Sidebar */}
          <aside className="hidden flex-col gap-1 border-r bg-muted/20 p-3 md:flex">
            <div className="mb-3 flex items-center gap-2 px-1">
              <LogoMark className="size-7 rounded-lg" />
              <LogoText className="[&>span:first-child]:text-sm" taglineClassName="max-w-36 text-[9px] leading-tight" />
            </div>
            <div className="flex items-center gap-2 rounded-lg bg-primary/10 px-2 py-1.5 text-xs font-semibold text-primary">
              <LayoutDashboard className="size-3.5" /> Business
            </div>
            <p className="mt-4 mb-1 px-2 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase">
              Agents
            </p>
            {agents.map((a) => (
              <div
                key={a.name}
                className={cn(
                  "flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs",
                  a.active ? "bg-background font-semibold shadow-sm" : "text-muted-foreground",
                )}
              >
                <AgentAvatar avatar={a.avatar} color={a.color} className="size-5 rounded-md" />
                {a.name}
              </div>
            ))}
            <div className="mt-1 flex items-center gap-2 px-2 py-1.5 text-xs text-muted-foreground">
              <Plus className="size-3.5" /> New agent
            </div>
          </aside>

          {/* Widget grid */}
          <div className="bg-muted/10 p-4 sm:p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <p className="text-sm font-bold">Good morning, Alex</p>
                <p className="text-[11px] text-muted-foreground">Updated by your agents 4 min ago</p>
              </div>
              <span className="rounded-full border bg-background px-2.5 py-1 text-[11px] font-medium">Customize</span>
            </div>

            <div className="grid grid-cols-6 gap-3">
              {/* Revenue chart */}
              <div className="col-span-6 rounded-2xl border bg-background p-4 sm:col-span-4">
                <div className="flex items-start justify-between">
                  <div>
                    <p className="text-[11px] font-medium text-muted-foreground">Revenue · this month</p>
                    <p className="mt-1 text-2xl font-extrabold tracking-tight">$48,290</p>
                  </div>
                  <span className="flex items-center gap-0.5 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-600">
                    <ArrowUpRight className="size-3" /> 12.4%
                  </span>
                </div>
                <div className="mt-4 flex h-24 items-end gap-1.5">
                  {bars.map((h, i) => (
                    <div
                      key={i}
                      style={{ height: `${h}%` }}
                      className={cn(
                        "flex-1 rounded-md",
                        i === bars.length - 1 ? "bg-gradient-to-t from-blue-600 to-sky-400" : "bg-primary/15",
                      )}
                    />
                  ))}
                </div>
              </div>

              {/* Ring */}
              <div className="col-span-3 flex flex-col items-center justify-center rounded-2xl border bg-background p-4 sm:col-span-2">
                <div className="relative size-20">
                  <svg viewBox="0 0 36 36" className="size-full -rotate-90">
                    <circle cx="18" cy="18" r="15.5" fill="none" strokeWidth="4" className="stroke-primary/12" />
                    <circle
                      cx="18"
                      cy="18"
                      r="15.5"
                      fill="none"
                      strokeWidth="4"
                      strokeLinecap="round"
                      strokeDasharray="97.4"
                      strokeDashoffset="26"
                      className="stroke-primary"
                    />
                  </svg>
                  <span className="absolute inset-0 flex items-center justify-center text-sm font-bold">73%</span>
                </div>
                <p className="mt-2 text-[11px] font-medium text-muted-foreground">Quarterly goal</p>
              </div>

              {/* Inbox */}
              <div className="col-span-3 rounded-2xl border bg-background p-4 sm:col-span-3">
                <p className="flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground">
                  <Mail className="size-3" /> Needs a reply
                </p>
                <ul className="mt-3 grid gap-2.5">
                  {[
                    ["Priya · Acme", "Contract redlines", "bg-rose-500"],
                    ["Daniel · Stripe", "Invoice question", "bg-amber-500"],
                    ["Mei · Linear", "Demo next week?", "bg-blue-500"],
                  ].map(([from, subj, dot]) => (
                    <li key={from} className="flex items-center gap-2">
                      <span className={cn("size-1.5 shrink-0 rounded-full", dot)} />
                      <span className="truncate text-xs font-semibold">{from}</span>
                      <span className="ml-auto hidden truncate text-[11px] text-muted-foreground sm:block">{subj}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {/* Checklist */}
              <div className="col-span-6 rounded-2xl border bg-background p-4 sm:col-span-3">
                <p className="text-[11px] font-medium text-muted-foreground">Today</p>
                <ul className="mt-3 grid gap-2">
                  {[
                    ["Send weekly report", true],
                    ["Review 3 new leads", true],
                    ["Post launch update", false],
                  ].map(([label, done]) => (
                    <li key={label as string} className="flex items-center gap-2 text-xs">
                      <span
                        className={cn(
                          "flex size-4 items-center justify-center rounded-md border",
                          done && "border-primary bg-primary text-primary-foreground",
                        )}
                      >
                        {done && <Check className="size-3" />}
                      </span>
                      <span className={cn(done && "text-muted-foreground line-through")}>{label as string}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Floating chat card */}
      <div className="absolute -bottom-10 -left-4 hidden w-72 rounded-2xl border bg-background p-4 shadow-2xl shadow-blue-900/20 motion-safe:animate-float lg:-left-14 lg:block">
        <div className="flex items-center gap-2">
          <AgentAvatar avatar="owl" color="blue" className="size-7 rounded-lg" />
          <p className="text-xs font-semibold">Sales Owl</p>
          <span className="ml-auto flex items-center gap-1 text-[10px] text-emerald-600">
            <span className="size-1.5 rounded-full bg-emerald-500" /> working
          </span>
        </div>
        <p className="mt-3 rounded-xl bg-muted px-3 py-2 text-xs leading-relaxed">
          I pulled this month&apos;s deals from HubSpot. Want me to keep this as a widget that updates every morning?
        </p>
        <div className="mt-3 flex gap-2">
          <span className="flex-1 rounded-lg bg-primary py-1.5 text-center text-[11px] font-semibold text-primary-foreground">
            Add widget
          </span>
          <span className="flex-1 rounded-lg border py-1.5 text-center text-[11px] font-medium">Not now</span>
        </div>
      </div>

      {/* Floating approval card */}
      <div className="absolute -top-8 -right-4 hidden w-64 rounded-2xl border bg-background p-4 shadow-2xl shadow-blue-900/20 [animation-delay:-3s] motion-safe:animate-float lg:-right-12 lg:block">
        <p className="flex items-center gap-1.5 text-[11px] font-semibold text-amber-600">
          <Sparkles className="size-3.5" /> Needs your approval
        </p>
        <p className="mt-2 text-xs font-semibold">Post to #sales in Slack</p>
        <p className="mt-1 text-[11px] text-muted-foreground">&ldquo;Weekly pipeline: 14 open deals, $182k…&rdquo;</p>
        <div className="mt-3 flex gap-2">
          <span className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-primary py-1.5 text-[11px] font-semibold text-primary-foreground">
            <Send className="size-3" /> Approve
          </span>
          <span className="flex-1 rounded-lg border py-1.5 text-center text-[11px] font-medium">Decline</span>
        </div>
      </div>
    </div>
  );
}
