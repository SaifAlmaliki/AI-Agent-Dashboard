import type { Metadata } from "next";
import { DetectionNotice } from "@/components/plant/detection-notice";
import { FilterLinks } from "@/components/plant/filter-links";
import { IncidentTable } from "@/components/plant/incident-table";
import { PlantMetaProvider } from "@/components/plant/plant-meta-provider";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { SourceBadge } from "@/components/plant/source-badge";
import { getIncidents, getMeta } from "@/lib/rca/client";
import { plantCopy, stackerLabel } from "@/lib/rca/copy";
import {
  INCIDENTS_PATH,
  INCIDENT_LIST_LIMIT,
  INCIDENT_STATUS_META,
  incidentsHref,
  incidentsUrl,
  parseIncidentView,
  type IncidentQuery,
  type IncidentStatus,
} from "@/lib/rca/incidents";
import type { SearchParam } from "@/lib/rca/search-params";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: plantCopy.incidents.title };

type Props = { searchParams: Promise<{ status?: SearchParam; stacker?: SearchParam; hours?: SearchParam }> };

const copy = plantCopy.incidents;
const STATUSES = Object.keys(INCIDENT_STATUS_META) as IncidentStatus[];

export default async function IncidentsPage({ searchParams }: Props) {
  const [params, user] = await Promise.all([searchParams, requireUser()]);
  const meta = await getMeta(user);
  if (!meta.ok) return <PlantUnavailable retryHref={INCIDENTS_PATH} />;

  const pilot = meta.data.rca_stackers[0];
  const view = parseIncidentView(params, meta.data.rca_stackers);
  const query: IncidentQuery = { ...view, limit: INCIDENT_LIST_LIMIT };
  const incidents = await getIncidents(user, query);
  if (!incidents.ok) return <PlantUnavailable retryHref={INCIDENTS_PATH} />;

  const href = (change: Partial<typeof view>) => incidentsHref({ ...view, ...change }, pilot);

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <PlantMetaProvider initial={meta.data} renderedAt={Date.now()}>
        <DetectionNotice />

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm text-muted-foreground">{view.stacker === undefined ? plantCopy.stacker.eyebrow : stackerLabel(view.stacker)}</p>
            <h1 className="font-heading text-3xl font-semibold tracking-tight">{copy.title}</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <SourceBadge meta={meta.data} />
            <ReadonlyBadge />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <FilterLinks
            label={copy.statusFilterLabel}
            options={[
              { label: copy.statusAll, href: href({ status: undefined }), active: view.status === undefined },
              ...STATUSES.map((status) => ({
                label: copy.statuses[status],
                href: href({ status }),
                active: view.status === status,
              })),
            ]}
          />
          <FilterLinks
            label={copy.rangeFilterLabel}
            options={copy.ranges.map((range) => ({
              label: range.label,
              href: href({ hours: range.hours }),
              active: view.hours === range.hours,
            }))}
          />
        </div>

        <IncidentTable key={incidentsUrl(query)} initial={incidents.data} query={query} />
      </PlantMetaProvider>
    </div>
  );
}
