import Link from "next/link";
import { UsageChart } from "@/components/settings/usage-chart";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatTokens } from "@/lib/usage/format";
import { USAGE_RANGES, type UsageReport } from "@/lib/usage/report";
import { cn } from "@/lib/utils";

const SOURCE_LABELS: Record<string, string> = {
  chat: "Chats",
  task: "Background tasks",
  widget: "Widget updates",
  schedule: "Scheduled tasks",
};
const KIND_LABELS: Record<string, string> = {
  agent: "Agent model",
  browser: "Cloud browser model",
  web_search: "Web search",
};

const num = (value: number) => value.toLocaleString("en-US");

/** The Usage section: totals, tokens per day, breakdowns and activity. */
export function UsageView({ report }: { report: UsageReport }) {
  const { days, totals, activity } = report;
  const empty = totals.totalTokens === 0;

  return (
    <div className="grid gap-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="grid gap-1">
          <h2 className="text-base font-semibold">Usage</h2>
          <p className="text-sm text-muted-foreground">Tokens your agents used in the last {days} days.</p>
        </div>
        <nav aria-label="Time range" className="inline-flex rounded-lg border bg-muted/40 p-0.5">
          {USAGE_RANGES.map((option) => (
            <Link
              key={option}
              href={`/dashboard/settings/usage?range=${option}`}
              aria-current={option === days ? "page" : undefined}
              scroll={false}
              className={cn(
                "rounded-md px-3 py-1 text-sm font-medium transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                option === days ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {option}d
            </Link>
          ))}
        </nav>
      </div>

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Total tokens" value={formatTokens(totals.totalTokens)} detail={`${num(totals.inputTokens)} in · ${num(totals.outputTokens)} out`} />
        <Stat label="Input tokens" value={formatTokens(totals.inputTokens)} detail={`${formatTokens(totals.cachedTokens)} from cache`} />
        <Stat label="Output tokens" value={formatTokens(totals.outputTokens)} detail={`${formatTokens(totals.reasoningTokens)} for reasoning`} />
        <Stat label="Agent runs" value={num(totals.runs)} detail="Chats, tasks, widgets, schedules" />
      </dl>

      <section aria-labelledby="daily-heading" className="grid gap-3 rounded-2xl border bg-card p-4 sm:p-5">
        <div className="flex items-baseline justify-between gap-2">
          <h3 id="daily-heading" className="text-sm font-semibold">
            Tokens per day
          </h3>
          <span className="text-xs text-muted-foreground">Days in UTC</span>
        </div>
        {empty ? (
          <p className="py-16 text-center text-sm text-muted-foreground">No usage yet in this period. Chat with an agent and it shows up here.</p>
        ) : (
          <>
            <UsageChart daily={report.daily} />
            <details className="text-sm">
              <summary className="cursor-pointer text-xs font-medium text-muted-foreground hover:text-foreground">View as table</summary>
              <Table className="mt-2">
                <TableHeader>
                  <TableRow>
                    <TableHead>Day</TableHead>
                    <TableHead className="text-right">Tokens</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {report.daily
                    .filter((d) => d.tokens > 0)
                    .map((d) => (
                      <TableRow key={d.date}>
                        <TableCell>{d.date}</TableCell>
                        <TableCell className="text-right tabular-nums">{num(d.tokens)}</TableCell>
                      </TableRow>
                    ))}
                </TableBody>
              </Table>
            </details>
          </>
        )}
      </section>

      {!empty && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Breakdown
            title="By model"
            columns={["Model", "Requests", "Tokens"]}
            rows={report.byModel.map((row) => ({
              key: row.model,
              cells: [
                <span key="m" className="block truncate font-medium">
                  {row.model}
                </span>,
                // The browser's model doesn't report a request count.
                row.requests ? num(row.requests) : "—",
                num(row.totalTokens),
              ],
            }))}
          />
          <Breakdown
            title="By agent"
            columns={["Agent", "Runs", "Tokens"]}
            rows={report.byAgent.map((row) => ({
              key: row.agentId ?? "none",
              cells: [
                row.agentId && row.name !== "Deleted agent" ? (
                  <Link key="a" href={`/dashboard/agents/${row.agentId}`} className="font-medium hover:underline">
                    {row.name}
                  </Link>
                ) : (
                  <span key="a" className="text-muted-foreground">
                    {row.name}
                  </span>
                ),
                num(row.runs),
                num(row.totalTokens),
              ],
            }))}
          />
          <Breakdown
            title="By activity"
            columns={["Started from", "Runs", "Tokens"]}
            rows={report.bySource.map((row) => ({ key: row.source, cells: [SOURCE_LABELS[row.source] ?? row.source, num(row.runs), num(row.totalTokens)] }))}
          />
          <Breakdown
            title="By kind of call"
            columns={["Used for", "Requests", "Tokens"]}
            rows={report.byKind.map((row) => ({
              key: row.kind,
              cells: [KIND_LABELS[row.kind] ?? row.kind, row.kind === "browser" ? "—" : num(row.requests), num(row.totalTokens)],
            }))}
          />
        </div>
      )}

      <section aria-labelledby="activity-heading" className="grid gap-3">
        <h3 id="activity-heading" className="text-sm font-semibold">
          Activity
        </h3>
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Stat label="Messages sent" value={num(activity.messagesSent)} detail={`Last ${days} days`} small />
          <Stat
            label="Background runs"
            value={num(activity.backgroundRuns)}
            detail={activity.failedRuns ? `${num(activity.failedRuns)} failed` : "None failed"}
            small
          />
          <Stat label="Agents" value={num(activity.agents)} detail="In your workspace" small />
          <Stat label="Live widgets" value={num(activity.activeWidgets)} detail="Updating on a schedule" small />
          <Stat label="Scheduled tasks" value={num(activity.activeSchedules)} detail="Turned on" small />
          <Stat label="Model requests" value={num(totals.requests)} detail={`Last ${days} days`} small />
        </dl>
      </section>
    </div>
  );
}

function Stat({ label, value, detail, small }: { label: string; value: string; detail: string; small?: boolean }) {
  return (
    <div className="grid gap-1 rounded-2xl border bg-card p-4">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className={cn("font-heading font-bold tracking-tight tabular-nums", small ? "text-xl" : "text-2xl")}>{value}</dd>
      <dd className="truncate text-xs text-muted-foreground">{detail}</dd>
    </div>
  );
}

function Breakdown({
  title,
  columns,
  rows,
}: {
  title: string;
  columns: [string, string, string];
  rows: { key: string; cells: React.ReactNode[] }[];
}) {
  return (
    <section className="grid content-start gap-2 rounded-2xl border bg-card p-4">
      <h3 className="text-sm font-semibold">{title}</h3>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{columns[0]}</TableHead>
            <TableHead className="text-right">{columns[1]}</TableHead>
            <TableHead className="text-right">{columns[2]}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.key}>
              <TableCell className="max-w-0 w-full">{row.cells[0]}</TableCell>
              <TableCell className="text-right tabular-nums">{row.cells[1]}</TableCell>
              <TableCell className="text-right tabular-nums">{row.cells[2]}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}
