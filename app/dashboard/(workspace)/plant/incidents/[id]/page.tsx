import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ChevronLeft } from "lucide-react";
import { DetectionNotice } from "@/components/plant/detection-notice";
import { DismissIncidentDialog } from "@/components/plant/dismiss-incident-dialog";
import { DismissedNote } from "@/components/plant/dismissed-note";
import { IncidentAnomalies } from "@/components/plant/incident-anomalies";
import { IncidentLiveRefresh } from "@/components/plant/incident-live-refresh";
import { IncidentStatusBadge } from "@/components/plant/incident-status-badge";
import { IncidentStopsTable } from "@/components/plant/incident-stops-table";
import { IncidentTimeline } from "@/components/plant/incident-timeline";
import { PlantMetaProvider } from "@/components/plant/plant-meta-provider";
import { PlantStreamProvider } from "@/components/plant/plant-stream-provider";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { IncidentSourceBadge, SourceBadge } from "@/components/plant/source-badge";
import { Badge } from "@/components/ui/badge";
import { getIncident, getMeta } from "@/lib/rca/client";
import { dismissedBy, plantCopy, stackerLabel } from "@/lib/rca/copy";
import { formatDuration, incidentHref, INCIDENTS_PATH, isUuid } from "@/lib/rca/incidents";
import { flagParam, searchHref, type SearchParam } from "@/lib/rca/search-params";
import { formatUtcTime } from "@/lib/rca/status";
import { requireApiAuth } from "@/lib/session";

export const metadata: Metadata = { title: plantCopy.incidents.detail.pageTitle };

type Props = {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ show_ignored?: SearchParam; show_info?: SearchParam }>;
};

const copy = plantCopy.incidents;

export default async function IncidentPage({ params, searchParams }: Props) {
  const [{ id }, query, auth] = await Promise.all([params, searchParams, requireApiAuth()]);
  if (!isUuid(id)) notFound();

  const showIgnored = flagParam(query.show_ignored);
  const showInfo = flagParam(query.show_info);
  const retryHref = incidentHref(id);
  const [meta, detail] = await Promise.all([getMeta(auth), getIncident(auth, id, { showIgnored, showInfo })]);
  if (!detail.ok && detail.status === 404) notFound();
  if (!meta.ok || !detail.ok) return <PlantUnavailable retryHref={retryHref} />;

  const { incident, stops, anomalies, timeline, windowStart, windowEnd, truncated } = detail.data;
  const dismissed = incident.status === "dismissed";
  const ended = incident.endedAt ?? null;
  const toggle = (change: Record<string, string | undefined>) => searchHref(retryHref, query, change);

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <PlantMetaProvider initial={meta.data}>
        <PlantStreamProvider assets={[]} freshnessS={meta.data.freshnessS}>
          <DetectionNotice />

          <div className="space-y-3">
            <Link
              href={INCIDENTS_PATH}
              className="inline-flex min-h-11 items-center gap-1 rounded-md text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring"
            >
              <ChevronLeft aria-hidden="true" className="size-4" />
              {copy.detail.back}
            </Link>
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="min-w-0">
                <p className="text-sm text-muted-foreground">{stackerLabel(incident.stacker)}</p>
                <h1 className="font-heading text-3xl font-semibold tracking-tight break-words">{incident.title}</h1>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <SourceBadge meta={meta.data} />
                <ReadonlyBadge />
                {dismissed ? null : <DismissIncidentDialog id={incident.id} />}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <IncidentStatusBadge status={incident.status} />
              <IncidentSourceBadge source={incident.source} />
              {incident.manual ? <Badge variant="outline">{plantCopy.banner.manual}</Badge> : null}
            </div>

            <dl className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
              <Fact label={copy.downtime}>{formatDuration(incident.downtimeS)}</Fact>
              <Fact label={copy.detail.started}>{formatUtcTime(incident.startedAt)}</Fact>
              <Fact label={copy.detail.ended}>{ended === null ? copy.detail.stillRunning : formatUtcTime(ended)}</Fact>
            </dl>

            {dismissed ? (
              <DismissedNote>
                {dismissedBy(incident.dismissedBy, formatUtcTime(incident.dismissedAt ?? null), incident.dismissReason)}
              </DismissedNote>
            ) : null}

            <IncidentLiveRefresh id={incident.id} />
          </div>

          {truncated ? <p className="text-sm text-muted-foreground">{copy.detail.truncated}</p> : null}

          <IncidentTimeline
            items={timeline}
            windowStart={windowStart}
            windowEnd={windowEnd}
            filters={[
              { label: copy.detail.showIgnored, href: toggle({ show_ignored: showIgnored ? undefined : "1" }), active: showIgnored },
              { label: copy.detail.showInfo, href: toggle({ show_info: showInfo ? undefined : "1" }), active: showInfo },
            ]}
          />

          <IncidentStopsTable stops={stops} />
          <IncidentAnomalies anomalies={anomalies} windowStart={windowStart} windowEnd={windowEnd} />
        </PlantStreamProvider>
      </PlantMetaProvider>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums">{children}</dd>
    </div>
  );
}
