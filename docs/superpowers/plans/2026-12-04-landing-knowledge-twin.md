# Landing knowledge-twin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite the public landing page so it describes a manufacturing knowledge twin, and replace the sales dashboard mock with one generated product image.

**Architecture:** All visitor-facing sentences live in `lib/landing/copy.ts`, which `node --test` can import. `app/page.tsx` renders that module and keeps the current section order, setup redirect, and session buttons. The hero picture is a static PNG. `components/landing/product-preview.tsx` is deleted.

**Tech Stack:** Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 4, lucide-react, `node --test`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-04-landing-knowledge-twin-design.md` (approved 2026-12-04). Copy below is that spec. Do not invent extra marketing sentences.
- Same section order: nav, hero, picture, source strip, features, how it works, templates, safety, FAQ, close, footer.
- Headline is "Find the cause on the line". The word "cause" keeps the existing blue gradient.
- Hero points: "OPC UA and MQTT", "Logs matched to a cause", "You approve every send".
- Strip id `connections`, label "Connections", line "Connects to the line you already run", chips: OPC UA, MQTT, PLCs, Historians, CMMS. No `AppLogo`.
- Feature spans stay `md:col-span-4`, then four `md:col-span-2`, then two `md:col-span-3`.
- Sample figures: Alarm / Press 2 / Stopped (rose), Matched / 2 logs / same minute (muted), Cause / 14 min / before the stop (muted).
- Do not read `DASHBOARD_TEMPLATES` on this page. Do not edit `lib/dashboard-options.ts` or the create-dashboard wizard.
- Hero image path: `public/landing/knowledge-twin-board.png`. Alt: "Knowledge twin board: Press 2 stopped, an OPC UA tag matched to an MQTT message, root cause 14 minutes before the stop."
- Image is one generated light product board, blue `#2563eb`. It shows Press 2 stopped, one OPC UA tag matched to one MQTT message, the sentence "Bearing temperature on Press 2 rose 14 minutes before the stop.", and a small approval card. No revenue, inbox, deals, or sales metrics.
- Use a plain `img`, not `next/image`. The image is not `aria-hidden`.
- Header button stays "Dashboard" when signed in and "Sign in" when signed out. Hero and close buttons stay "Open your board" / "Sign in".
- Unconfigured installs (`!isAppConfigured()`) still return `<SetupScreen />`.
- No OPC UA client, MQTT client, or root-cause engine. This is a page change only.
- Tests run with `npm test` (`node --test` over `lib/**/*.test.ts`). Import sibling files with a `.ts` suffix, as `lib/auth/policy.test.ts` does.
- Shell is PowerShell. Commit only when the user has asked for commits. The commit blocks below are the messages to use when they have.

---

### Task 1: Landing copy module

**Files:**
- Create: `lib/landing/copy.ts`
- Create: `lib/landing/copy.test.ts`

**Interfaces:**
- Consumes: nothing
- Produces:
  - `heroImage: { src: "/landing/knowledge-twin-board.png"; alt: string }`
  - `sourceStrip: { id: "connections"; label: "Connections"; line: string; sources: readonly ["OPC UA", "MQTT", "PLCs", "Historians", "CMMS"] }`
  - `hero`, `features`, `steps`, `templates`, `safety`, `close`, `footerBlurb` as exported below
  - `landingFaqs(appCount: number): { q: string; a: string }[]`
  - `landingPlainText(appCount: number): string`
  - `FeatureIcon = "logs" | "match" | "cause" | "connect" | "shift" | "memory" | "agents"`
  - `PillTone = "rose" | "muted"`

- [ ] **Step 1: Write the failing test**

Create `lib/landing/copy.test.ts`:

```ts
import assert from "node:assert/strict";
import { test } from "node:test";
import { features, hero, heroImage, landingFaqs, landingPlainText, safety, sourceStrip, steps, templates } from "./copy.ts";

const banned = ["MRR", "Signups", "Churn", "Sales Owl", "HubSpot", "credit card", "Ready in 2 minutes", "#sales", "inbox", "revenue"];

test("landing copy states the knowledge twin and skips the sales story", () => {
  const text = landingPlainText(26);
  for (const word of banned) {
    assert.equal(text.toLowerCase().includes(word.toLowerCase()), false, word);
  }
  assert.match(text, /Find the cause on the line/);
  assert.match(text, /OPC UA and MQTT/);
  assert.match(text, /Connects to the line you already run/);
  assert.match(text, /One twin\. The logs behind the cause\./);
  assert.match(text, /From the broker to a cause on the board/);
  assert.match(text, /Start from the board that matches the job/);
  assert.match(text, /The twin can read the line/);
  assert.match(text, /Find the cause on your line/);
  assert.match(text, /A knowledge twin that matches asset logs and asks before it acts/);
});

test("hero image alt and path are fixed", () => {
  assert.equal(heroImage.src, "/landing/knowledge-twin-board.png");
  assert.equal(
    heroImage.alt,
    "Knowledge twin board: Press 2 stopped, an OPC UA tag matched to an MQTT message, root cause 14 minutes before the stop.",
  );
});

test("sample pills use rose only for Stopped", () => {
  assert.deepEqual(features.cards[0].stats?.map((s) => [s.label, s.value, s.delta, s.tone]), [
    ["Alarm", "Press 2", "Stopped", "rose"],
    ["Matched", "2 logs", "same minute", "muted"],
    ["Cause", "14 min", "before the stop", "muted"],
  ]);
});

test("strip, steps, templates, and safety match the spec", () => {
  assert.equal(sourceStrip.id, "connections");
  assert.deepEqual(sourceStrip.sources, ["OPC UA", "MQTT", "PLCs", "Historians", "CMMS"]);
  assert.deepEqual(steps.map((s) => s.title), ["Connect the line", "Match the logs", "Pin it, then approve"]);
  assert.deepEqual(templates.cards.map((c) => c.title), ["Line health", "Maintenance", "Quality"]);
  assert.equal(templates.blank, "Or start blank and let the twin suggest what to watch.");
  assert.equal(safety.items.length, 4);
  assert.equal(hero.highlight, "cause");
});

test("the systems answer counts connected apps and still names Gmail and Slack", () => {
  const last = landingFaqs(26).at(-1);
  assert.equal(last?.q, "Which systems does it connect to?");
  assert.match(last?.a ?? "", /26 connected apps/);
  assert.match(last?.a ?? "", /Gmail, Slack/);
  assert.match(last?.a ?? "", /OPC UA, MQTT, PLCs, historians, and a CMMS/);
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test -- lib/landing/copy.test.ts`

Expected: FAIL. Node reports it cannot find `./copy.ts`.

- [ ] **Step 3: Write `lib/landing/copy.ts`**

```ts
export const heroImage = {
  src: "/landing/knowledge-twin-board.png",
  alt: "Knowledge twin board: Press 2 stopped, an OPC UA tag matched to an MQTT message, root cause 14 minutes before the stop.",
} as const;

export const sourceStrip = {
  id: "connections",
  label: "Connections",
  line: "Connects to the line you already run",
  sources: ["OPC UA", "MQTT", "PLCs", "Historians", "CMMS"] as const,
};

export const hero = {
  badge: "Knowledge twin",
  headlineBefore: "Find the ",
  highlight: "cause",
  headlineAfter: " on the line",
  paragraph:
    "blyzk is the knowledge twin for your assets. It connects over OPC UA and MQTT, collects their logs, and matches them until the root cause is clear. Agents keep the board up to date, and nothing goes out until you approve it.",
  points: ["OPC UA and MQTT", "Logs matched to a cause", "You approve every send"] as const,
};

export type FeatureIcon = "logs" | "match" | "cause" | "connect" | "shift" | "memory" | "agents";
export type PillTone = "rose" | "muted";

export type FeatureStat = { label: string; value: string; delta: string; tone: PillTone };

export type FeatureCard = {
  icon: FeatureIcon;
  title: string;
  body: string;
  span: string;
  stats?: FeatureStat[];
};

export const features: { eyebrow: string; title: string; body: string; cards: FeatureCard[] } = {
  eyebrow: "Features",
  title: "One twin. The logs behind the cause.",
  body: "Connect the assets, match what they reported, and keep the finding on the board.",
  cards: [
    {
      icon: "logs",
      span: "md:col-span-4",
      title: "Asset logs, collected",
      body: "OPC UA tags and MQTT messages come in from the line. Each asset keeps its own log on the twin.",
      stats: [
        { label: "Alarm", value: "Press 2", delta: "Stopped", tone: "rose" },
        { label: "Matched", value: "2 logs", delta: "same minute", tone: "muted" },
        { label: "Cause", value: "14 min", delta: "before the stop", tone: "muted" },
      ],
    },
    {
      icon: "match",
      span: "md:col-span-2",
      title: "Matched, not just stored",
      body: "The twin lines up a tag, a message, and the clock. What agrees stays quiet. What diverges is the trail.",
    },
    {
      icon: "cause",
      span: "md:col-span-2",
      title: "A named root cause",
      body: "When the logs match, blyzk states the cause in plain language: what changed, on which asset, and how long before the stop.",
    },
    {
      icon: "connect",
      span: "md:col-span-2",
      title: "OPC UA and MQTT",
      body: "Point blyzk at your broker and your servers. The twin keeps listening while the line runs.",
    },
    {
      icon: "shift",
      span: "md:col-span-2",
      title: "On every shift",
      body: "Compare this shift with the last good run. Confirm once, and it runs at the time you set.",
    },
    {
      icon: "memory",
      span: "md:col-span-3",
      title: "What the twin remembers",
      body: "Each finding stays on the asset. The next stop starts from the last cause, not from a blank page.",
    },
    {
      icon: "agents",
      span: "md:col-span-3",
      title: "Agents, the board, your OK",
      body: "Agents read the twin, pin the finding to the board, and ask before they send it anywhere.",
    },
  ],
};

export const howItWorks = {
  eyebrow: "How it works",
  title: "From the broker to a cause on the board",
};

export const steps = [
  {
    icon: "plug",
    title: "Connect the line",
    body: "Point blyzk at your OPC UA servers and MQTT broker. PLCs, historians, and the CMMS come in the same way.",
  },
  {
    icon: "match",
    title: "Match the logs",
    body: "The twin collects what each asset reported, lines up the tag, the message, and the time, and names the root cause.",
  },
  {
    icon: "approve",
    title: "Pin it, then approve",
    body: "Agents put the finding on the board. Anything that gets sent waits for your OK.",
  },
] as const;

export const templates = {
  eyebrow: "Built for the line",
  title: "Start from the board that matches the job",
  cards: [
    { icon: "activity", title: "Line health", body: "Live assets, alarms, and the last match on the line you are running." },
    { icon: "wrench", title: "Maintenance", body: "The cause, the asset, and how long it led the stop, ready for the next job." },
    { icon: "quality", title: "Quality", body: "Logs compared with the last good run, so a drift shows up before the batch does." },
  ],
  blank: "Or start blank and let the twin suggest what to watch.",
} as const;

export const safety = {
  eyebrow: "Safety",
  title: "The twin can read the line. It asks before it acts.",
  items: [
    { icon: "shield", title: "Approval before anything is sent", body: "Reading logs is automatic. A note, a post, or a change waits for your click." },
    { icon: "lock", title: "Plant data stays on the twin", body: "Logs from OPC UA and MQTT are not sent out to the open web." },
    { icon: "clock", title: "A schedule repeats only what you confirmed", body: "The comparison, the time, and the destination are fixed when you confirm." },
    { icon: "cable", title: "Connections stay sealed", body: "Broker and server credentials stay on the server, and each approval works once." },
  ],
} as const;

export const close = {
  title: "Find the cause on your line.",
  body: "Connect OPC UA and MQTT, and put the first finding on the board.",
};

export const footerBlurb = "A knowledge twin that matches asset logs and asks before it acts.";

export function landingFaqs(appCount: number): { q: string; a: string }[] {
  return [
    {
      q: "What is blyzk?",
      a: "The knowledge twin for your assets. It connects over OPC UA and MQTT, collects their logs, matches them, and states the root cause. Agents keep that finding on a board.",
    },
    { q: "Do I need my own AI key?", a: "No. Agents run on the built-in model." },
    {
      q: "Can an agent send a finding without me?",
      a: "No. Anything that leaves the board shows an approval card first. A schedule can only repeat the action you confirmed.",
    },
    {
      q: "How often does the twin look?",
      a: "On the schedule you set, by shift or by the clock. You can also run a match now.",
    },
    {
      q: "Which systems does it connect to?",
      a: `OPC UA, MQTT, PLCs, historians, and a CMMS. Agents can also use the ${appCount} connected apps, including Gmail, Slack, and the rest of the directory, when you want a finding sent on.`,
    },
  ];
}

export function landingPlainText(appCount: number): string {
  const parts: string[] = [
    heroImage.alt,
    sourceStrip.line,
    sourceStrip.label,
    ...sourceStrip.sources,
    hero.badge,
    `${hero.headlineBefore}${hero.highlight}${hero.headlineAfter}`,
    hero.paragraph,
    ...hero.points,
    features.eyebrow,
    features.title,
    features.body,
    howItWorks.eyebrow,
    howItWorks.title,
    templates.eyebrow,
    templates.title,
    templates.blank,
    safety.eyebrow,
    safety.title,
    close.title,
    close.body,
    footerBlurb,
  ];
  for (const card of features.cards) {
    parts.push(card.title, card.body);
    for (const stat of card.stats ?? []) parts.push(stat.label, stat.value, stat.delta);
  }
  for (const step of steps) parts.push(step.title, step.body);
  for (const card of templates.cards) parts.push(card.title, card.body);
  for (const item of safety.items) parts.push(item.title, item.body);
  for (const faq of landingFaqs(appCount)) parts.push(faq.q, faq.a);
  return parts.join("\n");
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test -- lib/landing/copy.test.ts`

Expected: PASS, 5 tests.

- [ ] **Step 5: Commit** (only if the user asked for commits)

```powershell
git add lib/landing/copy.ts lib/landing/copy.test.ts
git commit -m "test: lock the landing knowledge-twin copy"
```

---

### Task 2: Hero image

**Files:**
- Create: `public/landing/knowledge-twin-board.png`
- Create: `lib/landing/hero-image.test.ts`
- Consumes: `heroImage.src` from `lib/landing/copy.ts`

**Interfaces:**
- Consumes: `heroImage.src` (the public URL, file lives at `public/landing/knowledge-twin-board.png`)
- Produces: that PNG on disk, at least 10 KB, PNG signature `89 50 4E 47 0D 0A 1A 0A`

- [ ] **Step 1: Write the failing test**

Create `lib/landing/hero-image.test.ts`:

```ts
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { heroImage } from "./copy.ts";

test("knowledge-twin hero image is a png in public/landing", () => {
  assert.equal(heroImage.src, "/landing/knowledge-twin-board.png");
  const buf = readFileSync(new URL("../../public/landing/knowledge-twin-board.png", import.meta.url));
  assert.equal(buf.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  assert.ok(buf.length > 10_000);
});
```

`import.meta.url` from `lib/landing/` resolves `../../public/landing/...` to the repo `public/landing/` folder.

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test -- lib/landing/hero-image.test.ts`

Expected: FAIL with ENOENT for `knowledge-twin-board.png`.

- [ ] **Step 3: Generate the image**

Create the directory `public/landing` and generate one landscape PNG (about 2400×1500) with this prompt:

> A clean light SaaS product screenshot, pale gray-white background, blue accent #2563eb, rounded white cards, soft shadow, wide margins, no people, no factory photograph, no dark mode. A dashboard titled "Line 2". Left column: Press 2 with a red Stopped status, Conveyor 1 running, Oven 3 running. Center: two log rows matched in the same minute, one labeled OPC UA with the tag Press2.BearingTemp, one labeled MQTT. A card whose text is exactly "Bearing temperature on Press 2 rose 14 minutes before the stop." A small approval card with the buttons Approve and Decline. No revenue, no money charts, no email inbox, no Slack, no HubSpot, no MRR.

Save it as `public/landing/knowledge-twin-board.png`.

Open the file and read it. Required readable pieces: "Press 2", a stopped state, "OPC UA", "MQTT", the bearing-temperature sentence, and an approval control. If any of those are missing or misspelled, generate again, up to three times, and keep the best file at the same path. Do not draw a second coded mock on top of it.

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test -- lib/landing/hero-image.test.ts`

Expected: PASS.

- [ ] **Step 5: Commit** (only if the user asked for commits)

```powershell
git add public/landing/knowledge-twin-board.png lib/landing/hero-image.test.ts
git commit -m "feat: add the knowledge-twin hero board image"
```

---

### Task 3: Render the page from the copy module

**Files:**
- Modify: `app/page.tsx` (replace the whole file)
- Delete: `components/landing/product-preview.tsx`
- Create: `lib/landing/page-source.test.ts`
- Modify: `CLAUDE.md` file map and progress log

**Interfaces:**
- Consumes: every export from `lib/landing/copy.ts`, plus `APPS.length` from `@/lib/apps/catalog`, `APP_NAME` and `Logo` from `@/components/brand/logo`, `getSession`, `isAppConfigured`, `SetupScreen`, `buttonVariants`, `cn`
- Produces: `/` renders the knowledge-twin page when the app is configured. `ProductPreview` is gone.

- [ ] **Step 1: Write the failing test**

Create `lib/landing/page-source.test.ts`:

```ts
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

test("the landing page renders the copy module and drops the sales mock", () => {
  const src = readFileSync(new URL("../../app/page.tsx", import.meta.url), "utf8");
  assert.match(src, /from "@\/lib\/landing\/copy"/);
  assert.match(src, /landingFaqs\(APPS\.length\)/);
  assert.match(src, /features\.cards\.map/);
  assert.match(src, /sourceStrip\.sources/);
  assert.match(src, /heroImage\.src/);
  assert.doesNotMatch(src, /ProductPreview|AppLogo|DASHBOARD_TEMPLATES|MRR|Sales Owl|HubSpot|#apps/);
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test -- lib/landing/page-source.test.ts`

Expected: FAIL. `app/page.tsx` still imports `ProductPreview` and links to `#apps`.

- [ ] **Step 3: Replace `app/page.tsx`**

```tsx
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
import { SetupScreen } from "@/components/setup/setup-screen";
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

export default async function Home() {
  if (!isAppConfigured()) return <SetupScreen />;

  const session = await getSession();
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
```

Delete `components/landing/product-preview.tsx`.

In `CLAUDE.md`, replace the `page.tsx` file-map line:

```
  page.tsx                           Not configured (no DATABASE_URL) → <SetupScreen>; else landing page (blyzk): sticky nav, hero, <ProductPreview>, app marquee, features bento,
                                     how it works, templates, safety, FAQ (<details>), CTA, footer; CTA → /dashboard if signed in
```

with:

```
  page.tsx                           Not configured (no DATABASE_URL) → <SetupScreen>; else knowledge-twin landing: hero image, plant-source strip, features, how it works,
                                     line/maintenance/quality cards, safety, FAQ (<details>), CTA, footer; CTA → /dashboard if signed in
```

Replace:

```
components/landing/product-preview.tsx  Static decorative dashboard mock for the hero (widgets, sidebar, floating chat + approval cards)
```

with:

```
lib/landing/copy.ts                  Landing sentences, hero image path, and landingPlainText() for tests
```

Append this progress-log line:

```
- 2026-12-04 — Landing page rewritten as a manufacturing knowledge twin (OPC UA, MQTT, asset logs, root cause) with a generated hero board.
```

- [ ] **Step 4: Run the tests**

Run: `npm test`

Expected: PASS, including the three new landing tests. `page-source` no longer finds `ProductPreview`.

- [ ] **Step 5: Commit** (only if the user asked for commits)

```powershell
git add app/page.tsx lib/landing/page-source.test.ts CLAUDE.md
git add -u components/landing/product-preview.tsx
git commit -m "feat: describe the landing page as a knowledge twin"
```

---

### Task 4: Check the page in the browser

**Files:** none, unless the check shows a mistake. Fix that mistake in the file that owns it and re-run `npm test`.

**Interfaces:**
- Consumes: the running Next.js app and a configured `DATABASE_URL` (otherwise `/` is the setup screen)
- Produces: a signed-off landing page

- [ ] **Step 1: Open `/` signed out**

Start `npm run dev` if it is not already running. Open `http://localhost:3000/`.

Confirm:

- Headline "Find the cause on the line", with "cause" in blue.
- The paragraph names the knowledge twin, OPC UA, MQTT, logs, root cause, agents, and approval.
- The three points under the buttons match the spec.
- The hero image shows Press 2 stopped, an OPC UA tag, an MQTT message, the bearing-temperature cause, and an approval card. It does not overflow the page.
- The strip reads "Connects to the line you already run" and shows OPC UA, MQTT, PLCs, Historians, CMMS. No SaaS logos.
- Nav "Connections" and the footer "Connections" link scroll to that strip.
- Feature cards, three steps, Line health / Maintenance / Quality, safety, five FAQ answers, and the close use the spec copy.
- "Sign in" goes to `/sign-in`. The header button says "Sign in", not "Open your board".

- [ ] **Step 2: Narrow width**

Set the viewport to about 390px wide. The headline wraps, the image stays inside the page, the feature cards stack, and the nav links hide (they are `md:flex`).

- [ ] **Step 3: Signed-in path, if a session exists**

The header says "Dashboard" and links to `/dashboard`. The hero and close buttons say "Open your board" and link to `/dashboard`. If no session is available, record that this path was not clicked.

- [ ] **Step 4: Wizard names unchanged**

Open `/dashboard/create` only if already signed in. Template names are still the existing wizard names (creator, daily, business, developer, marketing), not Line health / Maintenance / Quality. If signed out, this route redirects; do not create an account to check it. The source test already proves the landing page does not import `DASHBOARD_TEMPLATES`.
