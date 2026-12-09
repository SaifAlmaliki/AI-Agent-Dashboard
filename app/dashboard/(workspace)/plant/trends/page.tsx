import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { SourceBadge } from "@/components/plant/source-badge";
import { TrendsView } from "@/components/plant/trends-view";
import { Card, CardContent } from "@/components/ui/card";
import { getAnomalies, getMeta, getSeries, getTags } from "@/lib/rca/client";
import { plantCopy, stackerLabel } from "@/lib/rca/copy";
import {
  MAX_TAGS,
  TRENDS_PATH,
  anomalyParams,
  defaultSelection,
  groupByAsset,
  inRcaScope,
  normalizeSeries,
  parseFixedWindow,
  parseRange,
  parseSelection,
  selectionKey,
  stackerOf,
  stackerPath,
  windowBounds,
  type Points,
} from "@/lib/rca/trends";
import { firstParam, type SearchParam } from "@/lib/rca/search-params";
import { requireApiAuth } from "@/lib/session";

export const metadata: Metadata = { title: plantCopy.trends.title };

type Props = { searchParams: Promise<{ asset?: SearchParam; tags?: SearchParam; range?: SearchParam; from?: SearchParam; to?: SearchParam }> };

export default async function TrendsPage({ searchParams }: Props) {
  const [query, auth] = await Promise.all([searchParams, requireApiAuth()]);
  const meta = await getMeta(auth);
  if (!meta.ok) return <PlantUnavailable retryHref={TRENDS_PATH} />;

  const pilot = meta.data.rcaStackers[0];
  const requested = firstParam(query.asset)?.trim().replace(/^\/+|\/+$/g, "");
  const asset = requested || (pilot === undefined ? undefined : stackerPath(pilot));
  if (asset !== undefined && !inRcaScope(asset, meta.data.rcaStackers)) notFound();

  const tags = asset === undefined ? null : await getTags(auth, asset);
  if (tags && !tags.ok) return <PlantUnavailable retryHref={TRENDS_PATH} />;
  const tagList = tags?.data ?? [];

  // Only tags that exist under the asset are charted, so a hand-edited URL can't reach data outside it.
  const known = new Set(tagList.map((info) => selectionKey(info.assetPath, info.tag)));
  const keys = (parseSelection(firstParam(query.tags)) ?? defaultSelection(tagList)).filter((key) => known.has(key)).slice(0, MAX_TAGS);
  const range = parseRange(firstParam(query.range));
  const fixedWindow = parseFixedWindow(firstParam(query.from), firstParam(query.to));
  const stacker = asset === undefined ? null : stackerOf(asset);

  const bounds = fixedWindow ?? windowBounds(meta.data.now, range);
  // A failed anomaly read only costs the bands: the chart is still drawn and the view says so.
  const anomaliesRequest =
    asset === undefined || !bounds
      ? null
      : getAnomalies(auth, anomalyParams({ stacker, range, fixed: fixedWindow }));

  const initialSeries: Record<string, Points> = {};
  if (bounds && keys.length > 0) {
    const answers = await Promise.all(
      groupByAsset(keys).map(async ({ asset: path, tags: names }) => ({
        path,
        result: await getSeries(auth, { asset: path, tags: names.join(","), start: bounds.start, end: bounds.end }),
      })),
    );
    for (const { path, result } of answers) {
      if (!result.ok) return <PlantUnavailable retryHref={TRENDS_PATH} />;
      Object.assign(initialSeries, normalizeSeries(path, result.data));
    }
  }
  const anomalies = await anomaliesRequest;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          {stacker !== null ? <p className="text-sm text-muted-foreground">{stackerLabel(stacker)}</p> : null}
          <h1 className="font-heading text-3xl font-semibold tracking-tight">{plantCopy.trends.title}</h1>
          {asset ? <p className="mt-1 font-mono text-xs text-muted-foreground">{asset}</p> : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SourceBadge meta={meta.data} />
          <ReadonlyBadge />
        </div>
      </div>

      {asset === undefined || tagList.length === 0 ? (
        <Card>
          <CardContent>
            <p className="py-10 text-center text-sm text-muted-foreground">{plantCopy.trends.noTags}</p>
          </CardContent>
        </Card>
      ) : (
        <TrendsView
          key={`${asset}|${keys.join(",")}|${fixedWindow ? `${fixedWindow.start}|${fixedWindow.end}` : range}`}
          asset={asset}
          tags={tagList}
          initialKeys={keys}
          initialRange={range}
          initialSeries={initialSeries}
          fixedWindow={fixedWindow}
          initialAnomalies={anomalies === null ? [] : anomalies.ok ? anomalies.data : null}
          initialWindowEnd={bounds ? Date.parse(bounds.end) : 0}
        />
      )}
    </div>
  );
}
