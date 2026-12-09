import type { ComponentType, ReactNode } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BadgeCheck,
  Cable,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  GitCompare,
  History,
  Lock,
  Plug,
  Radio,
  ScrollText,
  Search,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { APP_NAME, Logo } from "@/components/brand/logo";
import { buttonVariants } from "@/components/ui/button";
import { APPS } from "@/lib/apps/catalog";
import {
  close,
  features,
  footerBlurb,
  hero,
  heroImage,
  howItWorks,
  landingFaqs,
  safety,
  sourceStrip,
  steps,
  templates,
  type FeatureIcon,
} from "@/lib/landing/copy";
import { NotConfigured } from "@/components/setup/not-configured";
import { nullOnApiError } from "@/lib/api/client";
import { getSession } from "@/lib/session";
import { isAppConfigured } from "@/lib/setup/status";
import { cn } from "@/lib/utils";

const featureIcons: Record<FeatureIcon, ComponentType<{ className?: string }>> = {
  logs: ScrollText,
  match: GitCompare,
  cause: Search,
  connect: Radio,
  shift: CalendarClock,
  memory: History,
  agents: ShieldCheck,
};

const stepIcons = { plug: Plug, match: GitCompare, approve: ShieldCheck };
const templateIcons = { activity: Activity, wrench: Wrench, quality: BadgeCheck };
const safetyIcons = { shield: ShieldCheck, lock: Lock, clock: CalendarClock, cable: Cable };

const marqueeSources = Array.from({ length: 4 }, () => sourceStrip.sources).flat();

// Reads RCA_API_URL and the session per request; prerendered at `docker build` (no RCA_API_URL there) it would say "not set up".
export const dynamic = "force-dynamic";

export default async function Home() {
  if (!isAppConfigured()) return <NotConfigured />;

  // With rca-api down the landing page still renders, as for a signed-out visitor
  const session = await nullOnApiError(getSession);
  const primaryHref = session ? "/dashboard" : "/sign-in";
  const primaryLabel = session ? "Open your board" : "Sign in";
  const faqs = landingFaqs(APPS.length);

  return (
    <div className="relative min-h-svh overflow-x-clip bg-background">
      <div className="pointer-events-none absolute -top-48 left-1/2 h-[620px] w-[1100px] -translate-x-1/2 rounded-full bg-gradient-to-b from-blue-500/20 via-sky-400/10 to-transparent blur-3xl" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[760px] bg-dots [mask-image:linear-gradient(to_bottom,black,transparent)]" />

      <header className="sticky top-0 z-40 border-b border-transparent bg-background/70 backdrop-blur-xl supports-[backdrop-filter]:bg-background/60">
        <div className="mx-auto flex min-h-16 max-w-6xl items-center justify-between px-4 py-2 sm:px-6">
          <Logo taglineClassName="max-sm:max-w-40" />
          <nav className="hidden items-center gap-8 text-sm font-medium text-muted-foreground md:flex">
            <a href="#features" className="transition-colors hover:text-foreground">Features</a>
            <a href="#how" className="transition-colors hover:text-foreground">How it works</a>
            <a href={`#${sourceStrip.id}`} className="transition-colors hover:text-foreground">{sourceStrip.label}</a>
            <a href="#faq" className="transition-colors hover:text-foreground">FAQ</a>
          </nav>
          <div className="flex items-center gap-1.5">
            <Link href={primaryHref} className={cn(buttonVariants(), "h-9 rounded-full px-4 shadow-md shadow-primary/25")}>
              {session ? "Dashboard" : "Sign in"}
            </Link>
          </div>
        </div>
      </header>

      <section className="relative z-10 mx-auto max-w-4xl px-4 pt-16 pb-16 text-center sm:px-6 md:pt-24">
        <span className="inline-flex items-center gap-2 rounded-full border border-primary/20 bg-background/80 py-1 pr-3 pl-1 text-xs font-medium shadow-sm backdrop-blur">
          <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-bold text-primary-foreground">NEW</span>
          {hero.badge}
        </span>
        <h1 className="mt-7 text-4xl leading-[1.05] font-extrabold tracking-tight text-balance sm:text-6xl md:text-7xl">
          {hero.headlineBefore}
          <span className="bg-gradient-to-r from-blue-600 via-blue-500 to-sky-400 bg-clip-text text-transparent">
            {hero.highlight}
          </span>
          {hero.headlineAfter}
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-pretty text-muted-foreground">{hero.paragraph}</p>
        <div className="mt-10 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <Link href={primaryHref} className={cn(buttonVariants(), "h-12 w-full rounded-full px-7 text-base shadow-xl shadow-primary/30 sm:w-auto")}>
            {primaryLabel}
            <ArrowRight className="size-4" />
          </Link>
          <a href="#how" className={cn(buttonVariants({ variant: "outline" }), "h-12 w-full rounded-full bg-background/70 px-7 text-base sm:w-auto")}>
            See how it works
          </a>
        </div>
        <ul className="mt-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-sm text-muted-foreground">
          {hero.points.map((t) => (
            <li key={t} className="flex items-center gap-1.5">
              <CheckCircle2 className="size-4 text-primary" />
              {t}
            </li>
          ))}
        </ul>
      </section>

      <section className="relative z-10 mx-auto max-w-6xl px-4 pb-28 sm:px-6">
        <img src={heroImage.src} alt={heroImage.alt} className="h-auto w-full rounded-[1.75rem] border bg-card shadow-2xl shadow-blue-900/15 ring-1 ring-black/5" />
      </section>

      <section id={sourceStrip.id} className="relative z-10 scroll-mt-20 border-y bg-muted/30 py-12">
        <p className="text-center text-sm font-medium text-muted-foreground">{sourceStrip.line}</p>
        <div className="relative mt-8 overflow-hidden [mask-image:linear-gradient(to_right,transparent,black_10%,black_90%,transparent)]">
          <div className="flex w-max gap-4 motion-safe:animate-marquee">
            {marqueeSources.map((name, i) => (
              <div
                key={`${name}-${i}`}
                aria-hidden={i >= sourceStrip.sources.length}
                className="rounded-2xl border bg-background px-4 py-2 text-sm font-medium whitespace-nowrap shadow-sm"
              >
                {name}
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="features" className="relative z-10 mx-auto max-w-6xl scroll-mt-20 px-4 py-28 sm:px-6">
        <SectionHeading eyebrow={features.eyebrow} title={features.title} body={features.body} />
        <div className="mt-14 grid gap-4 md:grid-cols-6">
          {features.cards.map((card) => {
            const Icon = featureIcons[card.icon];
            return (
              <Feature key={card.title} className={card.span} icon={Icon} title={card.title} body={card.body}>
                {card.stats && (
                  <div className="mt-6 grid grid-cols-3 gap-3">
                    {card.stats.map((stat) => (
                      <MiniStat key={stat.label} label={stat.label} value={stat.value} delta={stat.delta} tone={stat.tone} />
                    ))}
                  </div>
                )}
              </Feature>
            );
          })}
        </div>
      </section>

      <section id="how" className="relative z-10 scroll-mt-20 bg-gradient-to-b from-muted/40 to-background py-28">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <SectionHeading eyebrow={howItWorks.eyebrow} title={howItWorks.title} />
          <ol className="relative mt-14 grid gap-6 md:grid-cols-3">
            <div className="pointer-events-none absolute top-7 right-[16%] left-[16%] hidden h-px bg-gradient-to-r from-transparent via-primary/40 to-transparent md:block" />
            {steps.map(({ icon, title, body }, i) => {
              const Icon = stepIcons[icon];
              return (
                <li key={title} className="relative flex flex-col items-center text-center">
                  <span className="relative flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-500 to-blue-700 text-white shadow-lg shadow-blue-600/30">
                    <Icon className="size-6" />
                    <span className="absolute -top-2 -right-2 flex size-6 items-center justify-center rounded-full border-2 border-background bg-foreground text-[11px] font-bold text-background">
                      {i + 1}
                    </span>
                  </span>
                  <h3 className="mt-6 text-lg font-semibold">{title}</h3>
                  <p className="mt-2 max-w-xs text-sm leading-relaxed text-muted-foreground">{body}</p>
                </li>
              );
            })}
          </ol>
        </div>
      </section>

      <section className="relative z-10 mx-auto max-w-6xl px-4 py-28 sm:px-6">
        <SectionHeading eyebrow={templates.eyebrow} title={templates.title} />
        <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {templates.cards.map((card) => {
            const Icon = templateIcons[card.icon];
            return (
              <div key={card.title} className="flex items-start gap-4 rounded-2xl border bg-card p-5 transition-colors hover:border-primary/30">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
                  <Icon className="size-5" />
                </span>
                <div>
                  <h3 className="font-semibold">{card.title}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{card.body}</p>
                </div>
              </div>
            );
          })}
          <div className="flex items-center gap-4 rounded-2xl border border-dashed p-5 text-muted-foreground">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-muted">
              <Sparkles className="size-5" />
            </span>
            <p className="text-sm">{templates.blank}</p>
          </div>
        </div>
      </section>

      <section className="relative z-10 mx-auto max-w-6xl px-4 pb-28 sm:px-6">
        <div className="overflow-hidden rounded-[2rem] border bg-card">
          <div className="grid lg:grid-cols-[1fr_1.4fr]">
            <div className="border-b p-8 sm:p-10 lg:border-r lg:border-b-0">
              <p className="text-sm font-semibold text-primary">{safety.eyebrow}</p>
              <h2 className="mt-3 text-3xl font-bold text-balance">{safety.title}</h2>
            </div>
            <div className="grid sm:grid-cols-2">
              {safety.items.map(({ icon, title, body }, i) => {
                const Icon = safetyIcons[icon];
                return (
                  <div key={title} className={cn("p-8", i < 3 && "border-b", i === 2 && "sm:border-b-0", i % 2 === 0 && "sm:border-r")}>
                    <Icon className="size-5 text-primary" />
                    <h3 className="mt-4 font-semibold">{title}</h3>
                    <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{body}</p>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      <section id="faq" className="relative z-10 mx-auto max-w-3xl scroll-mt-20 px-4 pb-28 sm:px-6">
        <SectionHeading eyebrow="FAQ" title="Questions, answered" />
        <div className="mt-12 divide-y rounded-2xl border bg-card">
          {faqs.map(({ q, a }) => (
            <details key={q} className="group px-6 py-5 [&_summary::-webkit-details-marker]:hidden">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-semibold">
                {q}
                <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" />
              </summary>
              <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{a}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="relative z-10 mx-auto max-w-6xl px-4 pb-24 sm:px-6">
        <div className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-blue-600 via-blue-700 to-indigo-800 px-6 py-16 text-center text-white shadow-2xl shadow-blue-700/30 sm:px-8">
          <div className="pointer-events-none absolute inset-0 [background-image:radial-gradient(rgb(255_255_255/0.12)_1px,transparent_1px)] [background-size:22px_22px]" />
          <div className="pointer-events-none absolute -top-24 -right-24 size-72 rounded-full bg-sky-300/25 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 -left-24 size-72 rounded-full bg-indigo-400/30 blur-3xl" />
          <h2 className="relative text-3xl font-bold text-balance sm:text-5xl">{close.title}</h2>
          <p className="relative mx-auto mt-4 max-w-xl text-blue-100">{close.body}</p>
          <Link href={primaryHref} className="relative mt-9 inline-flex h-12 items-center gap-2 rounded-full bg-white px-7 font-semibold text-blue-700 shadow-lg transition-transform hover:scale-[1.03]">
            {primaryLabel}
            <ArrowRight className="size-4" />
          </Link>
        </div>
      </section>

      <footer className="relative z-10 border-t">
        <div className="mx-auto grid max-w-6xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-[1.5fr_1fr_1fr]">
          <div>
            <Logo />
            <p className="mt-4 max-w-xs text-sm text-muted-foreground">{footerBlurb}</p>
          </div>
          <FooterCol
            title="Product"
            links={[
              ["Features", "#features"],
              ["How it works", "#how"],
              [sourceStrip.label, `#${sourceStrip.id}`],
              ["FAQ", "#faq"],
            ]}
          />
          <FooterCol title="Account" links={session ? [["Dashboard", "/dashboard"]] : [["Sign in", "/sign-in"]]} />
        </div>
        <div className="border-t">
          <p className="mx-auto max-w-6xl px-4 py-6 text-xs text-muted-foreground sm:px-6">
            © {new Date().getFullYear()} {APP_NAME}. All rights reserved.
          </p>
        </div>
      </footer>
    </div>
  );
}

function SectionHeading({ eyebrow, title, body }: { eyebrow: string; title: string; body?: string }) {
  return (
    <div className="mx-auto max-w-2xl text-center">
      <p className="text-sm font-semibold text-primary">{eyebrow}</p>
      <h2 className="mt-3 text-3xl font-bold text-balance sm:text-4xl">{title}</h2>
      {body && <p className="mt-4 text-pretty text-muted-foreground">{body}</p>}
    </div>
  );
}

function Feature({
  icon: Icon,
  title,
  body,
  className,
  children,
}: {
  icon: ComponentType<{ className?: string }>;
  title: string;
  body: string;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div className={cn("group rounded-3xl border bg-card p-6 transition-all hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-xl hover:shadow-blue-900/5 sm:p-7", className)}>
      <span className="flex size-11 items-center justify-center rounded-2xl bg-accent text-accent-foreground transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
        <Icon className="size-5" />
      </span>
      <h3 className="mt-5 text-lg font-semibold">{title}</h3>
      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{body}</p>
      {children}
    </div>
  );
}

function MiniStat({ label, value, delta, tone }: { label: string; value: string; delta: string; tone: "rose" | "muted" }) {
  return (
    <div className="rounded-2xl border bg-background p-3 sm:p-4">
      <p className="text-[11px] font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-extrabold tracking-tight sm:text-xl">{value}</p>
      <span className={cn("mt-1 inline-block rounded-full px-1.5 py-0.5 text-[10px] font-semibold", tone === "rose" ? "bg-rose-500/10 text-rose-600" : "bg-muted text-muted-foreground")}>
        {delta}
      </span>
    </div>
  );
}

function FooterCol({ title, links }: { title: string; links: [string, string][] }) {
  return (
    <div>
      <p className="text-sm font-semibold">{title}</p>
      <ul className="mt-4 grid gap-2.5 text-sm text-muted-foreground">
        {links.map(([label, href]) => (
          <li key={label}>
            <a href={href} className="transition-colors hover:text-foreground">{label}</a>
          </li>
        ))}
      </ul>
    </div>
  );
}
