"use client";

import { useId } from "react";
import { Area, AreaChart, Bar, BarChart, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { WidgetData, WidgetSize } from "@/lib/widgets/spec";
import type { WidgetThemeClasses } from "@/lib/widgets/themes";
import { cn } from "@/lib/utils";

const MARGIN = { top: 6, right: 6, bottom: 0, left: 6 };
/** Runs to the card's edges. The right side keeps room for the dot on the latest point. */
const BLEED_MARGIN = { top: 6, right: 8, bottom: 0, left: 0 };

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: readonly { value?: unknown }[]; label?: unknown }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border bg-popover px-2 py-1 text-[11px] whitespace-nowrap text-popover-foreground shadow-md">
      <span className="text-muted-foreground">{String(label)}</span> <span className="font-semibold tabular-nums">{Number(payload[0].value).toLocaleString()}</span>
    </div>
  );
}

/** One series with no legend, because the widget's title names it. Only Large has room for an axis, which marks the start and end. */
export function WidgetChart({ series, form, size, theme, interactive, bleed = false }: { series: NonNullable<WidgetData["series"]>; form: "area" | "line" | "bars"; size: WidgetSize; theme: WidgetThemeClasses; interactive: boolean; bleed?: boolean }) {
  const { points, label } = series;
  const margin = bleed ? BLEED_MARGIN : MARGIN;
  const fadeId = useId();
  const last = points.length - 1;
  // A chart that runs to the card's edges has nowhere to print its end labels without clipping them.
  const showAxis = size === "large" && points.length > 1 && !bleed;
  // Bars and areas need a zero baseline to be honest about size. A line is about shape, so it can zoom in.
  const domain: [number | string, number | string] = form === "line" ? ["auto", "auto"] : [(min: number) => Math.min(min, 0), "auto"] as never;

  const axis = showAxis && (
    <XAxis dataKey="label" ticks={[points[0].label, points[last].label]} interval="preserveStartEnd" tickLine={false} axisLine={false} height={18} tick={{ fontSize: 10, className: theme.axis }} />
  );
  const yAxis = <YAxis hide domain={domain} />;
  const tooltip = interactive && <Tooltip content={<ChartTooltip />} cursor={form === "bars" ? { fill: "currentColor", opacity: 0.08 } : { stroke: "currentColor", strokeOpacity: 0.4 }} isAnimationActive={false} wrapperStyle={{ zIndex: 20 }} />;
  const endDot = (props: { cx?: number; cy?: number; index?: number }) => (props.index === last && props.cx != null && props.cy != null ? <circle key="end" cx={props.cx} cy={props.cy} r={4} fill="currentColor" /> : <g key={props.index} />);

  return (
    <div className={cn("h-full min-h-0 w-full", theme.mark)}>
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 300, height: 100 }}>
        {form === "bars" ? (
          <BarChart data={points} margin={margin} barCategoryGap={2}>
            {axis}
            {yAxis}
            {tooltip}
            <Bar dataKey="value" fill="currentColor" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false}>
              {/* The latest period stands out, since that's what the widget is for. */}
              {points.map((point, index) => (
                <Cell key={point.label} fillOpacity={index === last ? 1 : 0.5} />
              ))}
            </Bar>
          </BarChart>
        ) : form === "line" ? (
          <LineChart data={points} margin={margin}>
            {axis}
            {yAxis}
            {tooltip}
            <Line dataKey="value" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" dot={endDot} activeDot={{ r: 4, fill: "currentColor", strokeWidth: 0 }} isAnimationActive={false} />
          </LineChart>
        ) : (
          <AreaChart data={points} margin={margin}>
            <defs>
              <linearGradient id={fadeId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="currentColor" stopOpacity={0.28} />
                <stop offset="100%" stopColor="currentColor" stopOpacity={0} />
              </linearGradient>
            </defs>
            {axis}
            {yAxis}
            {tooltip}
            <Area dataKey="value" stroke="currentColor" strokeWidth={2} fill={`url(#${fadeId})`} strokeLinecap="round" strokeLinejoin="round" dot={endDot} activeDot={{ r: 4, fill: "currentColor", strokeWidth: 0 }} isAnimationActive={false} />
          </AreaChart>
        )}
      </ResponsiveContainer>
      {/* Tooltips only work with a pointer, so this gives screen readers every value. */}
      <table className="sr-only">
        <caption>{label}</caption>
        <tbody>
          {points.map((point) => (
            <tr key={point.label}>
              <th scope="row">{point.label}</th>
              <td>{point.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
