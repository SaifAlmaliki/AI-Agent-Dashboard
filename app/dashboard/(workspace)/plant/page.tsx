import type { Metadata } from "next";
import { AlarmsPerStacker } from "@/components/plant/alarms-per-stacker";
import { DetectionNotice } from "@/components/plant/detection-notice";
import { PlantMetaProvider } from "@/components/plant/plant-meta-provider";
import { PlantStreamProvider } from "@/components/plant/plant-stream-provider";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { PriorityStopBanner } from "@/components/plant/priority-stop-banner";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { SourceBadge } from "@/components/plant/source-badge";
import { StackerGrid } from "@/components/plant/stacker-grid";
import { TopAlarms } from "@/components/plant/top-alarms";
import { getAlarmsPerStacker, getAssets, getIncidents, getMeta, getTopAlarms } from "@/lib/rca/client";
import { plantCopy } from "@/lib/rca/copy";
import { OPEN_INCIDENTS_QUERY } from "@/lib/rca/incidents";
import { requireApiAuth } from "@/lib/session";

export const metadata: Metadata = { title: plantCopy.nav.group };

export default async function PlantOverviewPage() {
  const auth = await requireApiAuth();
  const [meta, assets, perStacker, top, incidents] = await Promise.all([
    getMeta(auth),
    getAssets(auth),
    getAlarmsPerStacker(auth, 24),
    // Without `stacker` the API answers for the first RCA stacker, which is the pilot one.
    getTopAlarms(auth, { hours: 24, limit: 5, buckets: 24 }),
    getIncidents(auth, OPEN_INCIDENTS_QUERY),
  ]);

  // Any failure, a 401 included, means the twin service can't be used right now (a 401 means the session ended while the page rendered, which the next navigation handles).
  if (!meta.ok || !assets.ok || !perStacker.ok) return <PlantUnavailable />;
  const pilot = meta.data.rcaStackers[0];
  if (pilot !== undefined && !top.ok) return <PlantUnavailable />;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <PlantMetaProvider initial={meta.data}>
        <PlantStreamProvider assets={[]} freshnessS={meta.data.freshnessS}>
          {/* Always mounted: after a failed read it shows the notice until a re-read through the BFF works, then the live list. */}
          <PriorityStopBanner initial={incidents.ok ? incidents.data : []} initialFailed={!incidents.ok} />
          <DetectionNotice />

          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="text-sm text-muted-foreground">{plantCopy.overview.eyebrow}</p>
              <h1 className="font-heading text-3xl font-semibold tracking-tight">{plantCopy.overview.title}</h1>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <SourceBadge meta={meta.data} />
              <ReadonlyBadge />
            </div>
          </div>

          <StackerGrid initialStates={assets.data.stackers.map((stacker) => stacker.state)} pilotStackers={meta.data.rcaStackers} />
        </PlantStreamProvider>
      </PlantMetaProvider>

      <div className="grid gap-6 lg:grid-cols-2">
        <AlarmsPerStacker initial={perStacker.data} />
        {pilot !== undefined && top.ok ? <TopAlarms stacker={pilot} initial={top.data} /> : null}
      </div>
    </div>
  );
}
