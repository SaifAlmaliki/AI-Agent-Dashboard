import Link from "next/link";
import {
  ArrowRight,
  BellRing,
  Bot,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  Globe,
  LayoutGrid,
  Lock,
  MessageSquareText,
  MousePointerClick,
  Palette,
  Plug,
  ShieldCheck,
  Sparkles,
  Wand2,
} from "lucide-react";
import { APP_NAME, Logo } from "@/components/brand/logo";
import { AppLogo } from "@/components/apps/app-logo";
import { ProductPreview } from "@/components/landing/product-preview";
import { buttonVariants } from "@/components/ui/button";
import { APPS } from "@/lib/apps/catalog";
import { DASHBOARD_TEMPLATES, dashboardIcon } from "@/lib/dashboard-options";
import { SetupScreen } from "@/components/setup/setup-screen";
import { getSession } from "@/lib/session";
import { isAppConfigured } from "@/lib/setup/status";
import { cn } from "@/lib/utils";

const steps = [
  {
    icon: Bot,
    title: "Create an agent",
    body: "Give it a name, a face and a few lines on how you work. It runs on a strong built-in model, no API keys needed.",
  },
  {
    icon: Plug,
    title: "Connect your apps",
    body: "Sign in to Gmail, Slack, HubSpot, GitHub and more in one click. Agents only see what you connect.",
  },
  {
    icon: LayoutGrid,
    title: "Ask, then pin it",
    body: "Ask a question in chat. Like the answer? Turn it into a live widget that keeps itself up to date.",
  },
];

const trust = [
  { icon: ShieldCheck, title: "Approval before anything is sent", body: "Reading is automatic. Sending, posting or changing data waits for your click." },
  { icon: Lock, title: "Your logins stay sealed", body: "App connections are managed by OAuth, and approval tokens are encrypted and single-use." },
  { icon: CalendarClock, title: "Schedules do only what you confirmed", body: "A scheduled run can't pick a new recipient or channel. The destination is fixed on the form." },
  { icon: Globe, title: "Private data stays private", body: "Once an agent reads your inbox or a signed-in site, it can't send that data to the open web." },
];

const faqs = [
  {
    q: `What is ${APP_NAME}?`,
    a: "A dashboard run by AI agents. You chat with agents that can search the web, use a cloud browser and work in your connected apps, and you pin their answers as widgets that refresh on a schedule.",
  },
  {
    q: "Do I need my own AI key?",
    a: "No. Every agent runs on our built-in model, so you can start without setting anything up.",
  },
  {
    q: "Can an agent send emails or post without me knowing?",
    a: "No. Anything that sends, posts or changes data shows an approval card first. Scheduled tasks can only repeat an action you confirmed on the schedule form, to the destination you set.",
  },
  {
    q: "How often do widgets update?",
    a: "Twice a day by default, around 8 AM and 6 PM in your timezone. You can change the times, pause updates or hit Update now whenever you like.",
  },
  {
    q: "Which apps can agents use?",
    a: `${APPS.length} today, including Gmail, Outlook, Google Calendar, Drive, Notion, Slack, GitHub, Linear, Jira, HubSpot, Salesforce, LinkedIn and YouTube. The cloud browser covers sites that have no app.`,
  },
];

const marqueeApps = APPS.slice(0, 20);

export default async function Home() {
  // A fresh download has no database or Auth yet: walk the developer through connecting CloudHike.dev first.
  if (!isAppConfigured()) return <SetupScreen />;

  const session = await getSession();
  const primaryHref = session ? "/dashboard" : "/sign-up";
  const primaryLabel = session ? "Open your board" : "Start free";

  return (
    <div className="relative min-h-svh overflow-x-clip bg-background">
      {/* Backdrop */}
      <div className="pointer-events-none absolute -top-48 left-1/2 h-[620px] w-[1100px] -translate-x-1/2 rounded-full bg-gradient-to-b from-blue-500/20 via-sky-400/10 to-transparent blur-3xl" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[760px] bg-dots [mask-image:linear-gradient(to_bottom,black,transparent)]" />

      {/* Nav */}
      <header className="sticky top-0 z-40 border-b border-transparent bg-background/70 backdrop-blur-xl supports-[backdrop-filter]:bg-background/60">
        <div className="mx-auto flex min-h-16 max-w-6xl items-center justify-between px-4 py-2 sm:px-6">
          <Logo taglineClassName="max-sm:max-w-40" />
          <nav className="hidden items-center gap-8 text-sm font-medium text-muted-foreground md:flex">
            <a href="#features" className="transition-colors hover:text-foreground">Features</a>
            <a href="#how" className="transition-colors hover:text-foreground">How it works</a>
            <a href="#apps" className="transition-colors hover:text-foreground">Apps</a>
            <a href="#faq" className="transition-colors hover:text-foreground">FAQ</a>
          </nav>
          <div className="flex items-center gap-1.5">
            {!session && (
              <Link href="/sign-in" className={cn(buttonVariants({ variant: "ghost" }), "hidden h-9 px-4 sm:inline-flex")}>
                Sign in
              </Link>
            )}
            <Link href={primaryHref} className={cn(buttonVariants(), "h-9 rounded-full px-4 shadow-md shadow-primary/25")}>
              {session ? "Dashboard" : "Get started"}
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative z-10 mx-auto max-w-4xl px-4 pt-16 pb-16 text-center sm:px-6 md:pt-24">
        <span className="inline-flex items-center gap-2 rounded-full border border-primary/20 bg-background/80 py-1 pr-3 pl-1 text-xs font-medium shadow-sm backdrop-blur">
          <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-bold text-primary-foreground">NEW</span>
          Agents that build their own widgets
        </span>
        <h1 className="mt-7 text-4xl leading-[1.05] font-extrabold tracking-tight text-balance sm:text-6xl md:text-7xl">
          The dashboard your{" "}
          <span className="bg-gradient-to-r from-blue-600 via-blue-500 to-sky-400 bg-clip-text text-transparent">
            AI agents
          </span>{" "}
          keep up to date
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-pretty text-muted-foreground">
          {APP_NAME} puts your numbers, inbox and to-dos on one board. Agents read your apps, browse the web and do the
          busywork, and nothing gets sent without your OK.
        </p>
        <div className="mt-10 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <Link
            href={primaryHref}
            className={cn(buttonVariants(), "h-12 w-full rounded-full px-7 text-base shadow-xl shadow-primary/30 sm:w-auto")}
          >
            {primaryLabel}
            <ArrowRight className="size-4" />
          </Link>
          <a
            href="#how"
            className={cn(buttonVariants({ variant: "outline" }), "h-12 w-full rounded-full bg-background/70 px-7 text-base sm:w-auto")}
          >
            See how it works
          </a>
        </div>
        <ul className="mt-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-sm text-muted-foreground">
          {["No credit card", "No API keys to manage", "Ready in 2 minutes"].map((t) => (
            <li key={t} className="flex items-center gap-1.5">
              <CheckCircle2 className="size-4 text-primary" />
              {t}
            </li>
          ))}
        </ul>
      </section>

      {/* Product preview */}
      <section className="relative z-10 mx-auto max-w-6xl px-4 pb-28 sm:px-6">
        <ProductPreview />
      </section>

      {/* App strip */}
      <section id="apps" className="relative z-10 scroll-mt-20 border-y bg-muted/30 py-12">
        <p className="text-center text-sm font-medium text-muted-foreground">
          Works with the {APPS.length} apps you already use
        </p>
        <div className="relative mt-8 overflow-hidden [mask-image:linear-gradient(to_right,transparent,black_10%,black_90%,transparent)]">
          <div className="flex w-max gap-4 motion-safe:animate-marquee">
            {[...marqueeApps, ...marqueeApps].map((app, i) => (
              <div
                key={`${app.slug}-${i}`}
                aria-hidden={i >= marqueeApps.length}
                className="flex items-center gap-2.5 rounded-2xl border bg-background py-2 pr-4 pl-2 shadow-sm"
              >
                <AppLogo slug={app.slug} className="size-8 rounded-lg p-1" />
                <span className="text-sm font-medium whitespace-nowrap">{app.name}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Features bento */}
      <section id="features" className="relative z-10 mx-auto max-w-6xl scroll-mt-20 px-4 py-28 sm:px-6">
        <SectionHeading
          eyebrow="Features"
          title="One board. A team of agents behind it."
          body="Everything an assistant would do for you, wired to a dashboard that never goes stale."
        />

        <div className="mt-14 grid gap-4 md:grid-cols-6">
          <Feature
            className="md:col-span-4"
            icon={LayoutGrid}
            title="Widgets that update themselves"
            body="Pick from 26 widget layouts: KPI strips, charts, rings, inbox lists, agendas and more. Drag, resize and restyle them, and your agent refreshes the data on a schedule."
          >
            <div className="mt-6 grid grid-cols-3 gap-3">
              <MiniStat label="MRR" value="$12.4k" delta="+8%" />
              <MiniStat label="Signups" value="318" delta="+21%" />
              <MiniStat label="Churn" value="1.9%" delta="-0.4%" />
            </div>
          </Feature>
          <Feature
            className="md:col-span-2"
            icon={MessageSquareText}
            title="Chat that does the work"
            body="Ask anything. Agents search, read pages, calculate and use your apps, and show each step as it happens."
          />
          <Feature
            className="md:col-span-2"
            icon={MousePointerClick}
            title="A cloud browser"
            body="For sites without an app, agents click and read in a real browser. Watch live, and sign in once to keep the session."
          />
          <Feature
            className="md:col-span-2"
            icon={ShieldCheck}
            title="You approve every send"
            body="Emails, posts and edits show up as a card with the exact content. One click to approve, one to decline."
          />
          <Feature
            className="md:col-span-2"
            icon={BellRing}
            title="Tasks on a schedule"
            body="&ldquo;Every Monday at 9, summarize last week's deals and post them to #sales.&rdquo; Confirm once, and it runs on time."
          />
          <Feature
            className="md:col-span-3"
            icon={Palette}
            title="Make it yours"
            body="Backgrounds, gradients, fonts, radius, shadows and patterns, per widget or for the whole board, with a live preview."
          />
          <Feature
            className="md:col-span-3"
            icon={Wand2}
            title="Edit with AI"
            body="&ldquo;Show this weekly instead and add a goal line.&rdquo; Your agent proposes the change, and nothing moves until you hit Apply."
          />
        </div>
      </section>

      {/* How it works */}
      <section id="how" className="relative z-10 scroll-mt-20 bg-gradient-to-b from-muted/40 to-background py-28">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <SectionHeading eyebrow="How it works" title="From sign-up to a live board in minutes" />
          <ol className="relative mt-14 grid gap-6 md:grid-cols-3">
            <div className="pointer-events-none absolute top-7 right-[16%] left-[16%] hidden h-px bg-gradient-to-r from-transparent via-primary/40 to-transparent md:block" />
            {steps.map(({ icon: Icon, title, body }, i) => (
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
            ))}
          </ol>
        </div>
      </section>

      {/* Templates */}
      <section className="relative z-10 mx-auto max-w-6xl px-4 py-28 sm:px-6">
        <SectionHeading
          eyebrow="Built for how you work"
          title="Start from a template, or a blank board"
          body="Run several boards side by side: one for the business, one for your day, one for your channel."
        />
        <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {DASHBOARD_TEMPLATES.filter((t) => t.key !== "blank").map((t) => {
            const Icon = dashboardIcon(templateIcon[t.key] ?? "layout-dashboard");
            return (
              <div key={t.key} className="flex items-start gap-4 rounded-2xl border bg-card p-5 transition-colors hover:border-primary/30">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
                  <Icon className="size-5" />
                </span>
                <div>
                  <h3 className="font-semibold">{t.name}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{t.description}</p>
                </div>
              </div>
            );
          })}
          <div className="flex items-center gap-4 rounded-2xl border border-dashed p-5 text-muted-foreground">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-muted">
              <Sparkles className="size-5" />
            </span>
            <p className="text-sm">Or start blank and let your agents suggest what to track.</p>
          </div>
        </div>
      </section>

      {/* Trust */}
      <section className="relative z-10 mx-auto max-w-6xl px-4 pb-28 sm:px-6">
        <div className="overflow-hidden rounded-[2rem] border bg-card">
          <div className="grid lg:grid-cols-[1fr_1.4fr]">
            <div className="border-b p-8 sm:p-10 lg:border-r lg:border-b-0">
              <p className="text-sm font-semibold text-primary">Safety</p>
              <h2 className="mt-3 text-3xl font-bold text-balance">Helpful agents, with you in charge</h2>
              <p className="mt-4 text-muted-foreground">
                Agents can read a lot to help you. They can&apos;t act on your behalf without asking first.
              </p>
            </div>
            <div className="grid sm:grid-cols-2">
              {trust.map(({ icon: Icon, title, body }, i) => (
                <div key={title} className={cn("p-8", i < 3 && "border-b", i === 2 && "sm:border-b-0", i % 2 === 0 && "sm:border-r")}>
                  <Icon className="size-5 text-primary" />
                  <h3 className="mt-4 font-semibold">{title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{body}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* FAQ */}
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

      {/* CTA */}
      <section className="relative z-10 mx-auto max-w-6xl px-4 pb-24 sm:px-6">
        <div className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-blue-600 via-blue-700 to-indigo-800 px-6 py-16 text-center text-white shadow-2xl shadow-blue-700/30 sm:px-8">
          <div className="pointer-events-none absolute inset-0 [background-image:radial-gradient(rgb(255_255_255/0.12)_1px,transparent_1px)] [background-size:22px_22px]" />
          <div className="pointer-events-none absolute -top-24 -right-24 size-72 rounded-full bg-sky-300/25 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 -left-24 size-72 rounded-full bg-indigo-400/30 blur-3xl" />
          <h2 className="relative text-3xl font-bold text-balance sm:text-5xl">Put your agents on the board</h2>
          <p className="relative mx-auto mt-4 max-w-xl text-blue-100">
            Create your first board and agent in under two minutes. Free to start.
          </p>
          <Link
            href={primaryHref}
            className="relative mt-9 inline-flex h-12 items-center gap-2 rounded-full bg-white px-7 font-semibold text-blue-700 shadow-lg transition-transform hover:scale-[1.03]"
          >
            {primaryLabel}
            <ArrowRight className="size-4" />
          </Link>
        </div>
      </section>

      <footer className="relative z-10 border-t">
        <div className="mx-auto grid max-w-6xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-[1.5fr_1fr_1fr]">
          <div>
            <Logo />
            <p className="mt-4 max-w-xs text-sm text-muted-foreground">
              AI agents that keep your dashboard current, and ask before they act.
            </p>
          </div>
          <FooterCol title="Product" links={[["Features", "#features"], ["How it works", "#how"], ["Apps", "#apps"], ["FAQ", "#faq"]]} />
          <FooterCol
            title="Account"
            links={session ? [["Dashboard", "/dashboard"]] : [["Sign in", "/sign-in"], ["Create account", "/sign-up"]]}
          />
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

const templateIcon: Record<string, string> = {
  creator: "sparkles",
  daily: "calendar",
  business: "briefcase",
  developer: "code",
  marketing: "target",
};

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
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  body: string;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "group rounded-3xl border bg-card p-6 transition-all hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-xl hover:shadow-blue-900/5 sm:p-7",
        className,
      )}
    >
      <span className="flex size-11 items-center justify-center rounded-2xl bg-accent text-accent-foreground transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
        <Icon className="size-5" />
      </span>
      <h3 className="mt-5 text-lg font-semibold">{title}</h3>
      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{body}</p>
      {children}
    </div>
  );
}

function MiniStat({ label, value, delta }: { label: string; value: string; delta: string }) {
  const good = label === "Churn" ? delta.startsWith("-") : delta.startsWith("+");
  return (
    <div className="rounded-2xl border bg-background p-3 sm:p-4">
      <p className="text-[11px] font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-extrabold tracking-tight sm:text-xl">{value}</p>
      <span className={cn("mt-1 inline-block rounded-full px-1.5 py-0.5 text-[10px] font-semibold", good ? "bg-emerald-500/10 text-emerald-600" : "bg-rose-500/10 text-rose-600")}>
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
            <a href={href} className="transition-colors hover:text-foreground">
              {label}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
