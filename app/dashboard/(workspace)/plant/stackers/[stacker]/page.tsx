import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ChevronLeft } from "lucide-react";
import { PlantMetaProvider } from "@/components/plant/plant-meta-provider";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { RecentIncidents, RecentIncidentsSkeleton } from "@/components/plant/recent-incidents";
import { SourceBadge } from "@/components/plant/source-badge";
import { StationList } from "@/components/plant/station-list";
import { getMeta, getStacker } from "@/lib/rca/client";
import { plantCopy, stackerLabel } from "@/lib/rca/copy";
import { requireUser } from "@/lib/session";

type Props = { params: Promise<{ stacker: string }> };

function parseStacker(value: string): number | null {
  return /^\d{1,3}$/.test(value) ? Number(value) : null;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const number = parseStacker((await params).stacker);
  return { title: number === null ? plantCopy.nav.group : stackerLabel(number) };
}

export default async function StackerPage({ params }: Props) {
  const [{ stacker }, user] = await Promise.all([params, requireUser()]);
  const number = parseStacker(stacker);
  if (number === null) notFound();

  const [meta, detail] = await Promise.all([getMeta(user), getStacker(user, number)]);
  if (!meta.ok) return <PlantUnavailable retryHref={`/dashboard/plant/stackers/${number}`} />;
  if (!meta.data.rca_stackers.includes(number)) notFound();
  if (!detail.ok) {
    if (detail.status === 404) notFound();
    return <PlantUnavailable retryHref={`/dashboard/plant/stackers/${number}`} />;
  }

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <div className="space-y-3">
        <Link
          href="/dashboard/plant"
          className="inline-flex min-h-11 items-center gap-1 rounded-md text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring"
        >
          <ChevronLeft aria-hidden="true" className="size-4" />
          {plantCopy.stacker.backToOverview}
        </Link>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm text-muted-foreground">{plantCopy.stacker.eyebrow}</p>
            <h1 className="font-heading text-3xl font-semibold tracking-tight">{stackerLabel(number)}</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <SourceBadge meta={meta.data} />
            <ReadonlyBadge />
          </div>
        </div>
      </div>

      <PlantMetaProvider initial={meta.data} renderedAt={Date.now()}>
        <StationList
          stacker={number}
          stackerPath={detail.data.path}
          initialState={detail.data.state}
          stations={detail.data.stations}
          freshnessS={meta.data.freshness_s}
        />
      </PlantMetaProvider>

      <Suspense fallback={<RecentIncidentsSkeleton />}>
        <RecentIncidents user={user} stacker={number} />
      </Suspense>
    </div>
  );
}
