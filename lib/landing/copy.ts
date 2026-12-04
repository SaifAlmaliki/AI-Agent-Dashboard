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
