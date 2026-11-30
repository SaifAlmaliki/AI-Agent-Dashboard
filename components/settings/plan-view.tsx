import { format } from "date-fns";
import { ArrowUpRight, Check } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import type { PlanUsage } from "@/lib/plan-limits";
import { PLAN_KEYS, PLANS, PRICING_URL } from "@/lib/plans";
import { formatTokens } from "@/lib/usage/format";
import { cn } from "@/lib/utils";

function Meter({ label, used, max, format: show = (v: number) => v.toLocaleString("en-US"), note }: { label: string; used: number; max: number; format?: (value: number) => string; note?: string }) {
  const ratio = max > 0 ? Math.min(used / max, 1) : 1;
  const full = used >= max;
  return (
    <div className="grid gap-2 rounded-xl border bg-card p-4">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-sm font-medium">{label}</span>
        <span className={cn("text-sm tabular-nums", full ? "font-semibold text-destructive" : "text-muted-foreground")}>
          {show(used)} / {show(max)}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.min(used, max)}>
        <div className={cn("h-full rounded-full transition-all", full ? "bg-destructive" : ratio >= 0.8 ? "bg-amber-500" : "bg-primary")} style={{ width: `${ratio * 100}%` }} />
      </div>
      {note && <span className="text-xs text-muted-foreground">{note}</span>}
    </div>
  );
}

/** Plan & pricing: what the current plan allows, how much of it is used, and the pricing table. */
export function PlanView({ usage }: { usage: PlanUsage }) {
  const { plan } = usage;

  return (
    <div className="grid gap-10">
      <section className="grid gap-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-base font-semibold">
              Current plan: <span className="text-primary">{plan.name}</span>
            </h2>
            <p className="text-sm text-muted-foreground">What you&apos;re using of your plan&apos;s limits.</p>
          </div>
          {plan.key === "free" && (
            <a href={PRICING_URL} target="_blank" rel="noopener noreferrer" className={buttonVariants({ size: "sm" })}>
              Upgrade to Pro
              <ArrowUpRight />
            </a>
          )}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <Meter label="AI agents" used={usage.agents} max={plan.maxAgents} />
          <Meter label="Live widgets" used={usage.widgets} max={plan.maxWidgets} note="Across all dashboards" />
          <Meter label="AI tokens this month" used={usage.tokens} max={plan.monthlyTokens} format={formatTokens} note={`Resets ${format(new Date(usage.resetsAt), "MMM d")}`} />
        </div>
      </section>

      <section className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-base font-semibold">Pricing</h2>
          <p className="text-sm text-muted-foreground">Payments are handled on TubeGuruji. Your plan updates here once you&apos;ve subscribed.</p>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          {PLAN_KEYS.map((key) => {
            const option = PLANS[key];
            const current = option.key === plan.key;
            const featured = option.key === "pro";
            return (
              <div key={key} className={cn("relative flex flex-col gap-5 rounded-2xl border bg-card p-6", featured && "border-primary shadow-lg shadow-primary/10 ring-1 ring-primary")}>
                {featured && <span className="absolute -top-3 left-6 rounded-full bg-primary px-2.5 py-0.5 text-xs font-semibold text-primary-foreground">Most popular</span>}
                <div className="grid gap-1">
                  <h3 className="font-heading text-lg font-bold">{option.name}</h3>
                  <p className="text-sm text-muted-foreground">{option.tagline}</p>
                </div>
                <div className="flex items-baseline gap-1">
                  <span className="font-heading text-4xl font-bold tracking-tight">${option.price}</span>
                  <span className="text-sm text-muted-foreground">/ month</span>
                </div>
                <ul className="grid flex-1 gap-2.5 text-sm">
                  {option.features.map((feature) => (
                    <li key={feature} className="flex items-start gap-2">
                      <Check className="mt-0.5 size-4 shrink-0 text-primary" />
                      {feature}
                    </li>
                  ))}
                </ul>
                {current ? (
                  <span className={cn(buttonVariants({ variant: "outline" }), "pointer-events-none w-full opacity-70")} aria-disabled>
                    Your current plan
                  </span>
                ) : (
                  <a href={PRICING_URL} target="_blank" rel="noopener noreferrer" className={cn(buttonVariants({ variant: featured ? "default" : "outline" }), "w-full")}>
                    {featured ? "Get Pro" : "View pricing"}
                    <ArrowUpRight />
                  </a>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
