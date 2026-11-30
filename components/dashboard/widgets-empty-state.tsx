import Link from "next/link";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Empty dashboard canvas. Agents make widgets, so the way to get one is to talk to an agent. */
export function WidgetsEmptyState({ firstAgentId }: { firstAgentId: string | null }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed bg-dots px-6 py-16 text-center">
      <WidgetsIllustration className="w-60 max-w-full" />
      <h2 className="mt-6 text-lg font-semibold tracking-tight">No widgets added yet</h2>
      <p className="mt-1.5 max-w-sm text-sm leading-relaxed text-muted-foreground">
        {firstAgentId ? "Ask an agent for a widget, or say yes when it suggests one. It keeps the data up to date for you." : "Create an AI agent from the sidebar, then ask it for a widget. It keeps the data up to date for you."}
      </p>
      {firstAgentId && (
        <Button className="mt-6 h-10 rounded-xl px-5 shadow-lg shadow-primary/25" render={<Link href={`/dashboard/agents/${firstAgentId}`} />} nativeButton={false}>
          <Sparkles />
          Ask an agent
        </Button>
      )}
    </div>
  );
}

function WidgetsIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 240 180" fill="none" aria-hidden className={className}>
      <circle cx="120" cy="96" r="80" className="fill-primary/6" />
      <circle cx="120" cy="96" r="58" className="fill-primary/6" />

      {/* Window */}
      <rect x="40" y="36" width="160" height="118" rx="14" className="fill-card stroke-border" strokeWidth="1.5" />
      <circle cx="54" cy="49" r="2.5" className="fill-muted-foreground/25" />
      <circle cx="63" cy="49" r="2.5" className="fill-muted-foreground/25" />
      <circle cx="72" cy="49" r="2.5" className="fill-muted-foreground/25" />
      <line x1="40" y1="60" x2="200" y2="60" className="stroke-border" strokeWidth="1.5" />

      {/* Bar chart widget */}
      <rect x="52" y="70" width="64" height="38" rx="8" className="fill-muted" />
      <rect x="60" y="92" width="7" height="9" rx="2" className="fill-primary/35" />
      <rect x="71" y="84" width="7" height="17" rx="2" className="fill-primary/55" />
      <rect x="82" y="88" width="7" height="13" rx="2" className="fill-primary/35" />
      <rect x="93" y="78" width="7" height="23" rx="2" className="fill-primary" />
      <rect x="60" y="76" width="20" height="3" rx="1.5" className="fill-muted-foreground/25" />

      {/* Line chart widget */}
      <rect x="124" y="70" width="64" height="38" rx="8" className="fill-muted" />
      <rect x="132" y="76" width="20" height="3" rx="1.5" className="fill-muted-foreground/25" />
      <path
        d="M132 99 L143 91 L153 95 L165 84 L180 88"
        className="stroke-primary"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="165" cy="84" r="2.5" className="fill-card stroke-primary" strokeWidth="1.5" />

      {/* Empty slot */}
      <rect
        x="52"
        y="116"
        width="136"
        height="28"
        rx="8"
        className="fill-primary/5 stroke-primary/40"
        strokeWidth="1.5"
        strokeDasharray="4 4"
      />
      <path d="M120 124 V136 M114 130 H126" className="stroke-primary" strokeWidth="2" strokeLinecap="round" />

      {/* Sparkle badge */}
      <circle cx="198" cy="38" r="15" className="fill-primary" />
      <path d="M198 29 L200.2 35.8 L207 38 L200.2 40.2 L198 47 L195.8 40.2 L189 38 L195.8 35.8 Z" fill="white" />

      {/* Floating dots */}
      <circle cx="30" cy="70" r="3" className="fill-primary/30" />
      <circle cx="214" cy="128" r="4" className="fill-primary/20" />
      <circle cx="26" cy="138" r="2" className="fill-primary/40" />
    </svg>
  );
}
