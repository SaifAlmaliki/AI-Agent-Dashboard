"use client";

import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { formatTokens } from "@/lib/usage/format";

/** One series, so no legend: the card's title names it. Blue passes contrast on the light and dark cards. */
const CONFIG = {
  tokens: { label: "Tokens", theme: { light: "#2a78d6", dark: "#3987e5" } },
} satisfies ChartConfig;

const dayLabel = (date: string) => new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });

/** Tokens per day. */
export function UsageChart({ daily }: { daily: { date: string; tokens: number }[] }) {
  return (
    <ChartContainer config={CONFIG} className="aspect-auto h-64 w-full">
      <BarChart data={daily} margin={{ top: 8, right: 4, bottom: 0, left: 4 }} barCategoryGap="20%">
        <CartesianGrid vertical={false} strokeOpacity={0.5} />
        <XAxis dataKey="date" tickLine={false} axisLine={false} tickMargin={8} minTickGap={24} tickFormatter={dayLabel} />
        <YAxis tickLine={false} axisLine={false} width={44} tickFormatter={(v: number) => formatTokens(v)} allowDecimals={false} />
        <ChartTooltip
          cursor={{ fill: "currentColor", opacity: 0.06 }}
          content={
            <ChartTooltipContent
              hideIndicator
              labelFormatter={(_, payload) => (payload?.[0]?.payload?.date ? dayLabel(payload[0].payload.date) : "")}
              formatter={(value) => (
                <div className="flex w-full items-center justify-between gap-4">
                  <span className="text-muted-foreground">Tokens</span>
                  <span className="font-mono font-medium text-foreground tabular-nums">{Number(value).toLocaleString()}</span>
                </div>
              )}
            />
          }
        />
        <Bar dataKey="tokens" fill="var(--color-tokens)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
      </BarChart>
    </ChartContainer>
  );
}
