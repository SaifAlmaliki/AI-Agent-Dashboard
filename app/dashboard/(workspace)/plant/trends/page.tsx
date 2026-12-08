import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { SourceBadge } from "@/components/plant/source-badge";
import { TrendsView } from "@/components/plant/trends-view";
import { Card, CardContent } from "@/components/ui/card";
import { getMeta, getSeries, getTags } from "@/lib/rca/client";
import { plantCopy, stackerLabel } from "@/lib/rca/copy";
import {
  MAX_TAGS,
  defaultSelection,
  groupByAsset,
  inRcaScope,
  normalizeSeries,
  parseRange,
  parseSelection,
  selectionKey,
  stackerPath,
  windowBounds,
  type Points,
} from "@/lib/rca/trends";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Trends" };

type Props = { searchParams: Promise<{ asset?: string | string[]; tags?: string | string[]; range?: string | string[] }> };

const first = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

export default async function TrendsPage({ searchParams }: Props) {
  const [query, user] = await Promise.all([searchParams, requireUser()]);
  const meta = await getMeta(user);
  if (!meta.ok) return <PlantUnavailable retryHref="/dashboard/plant/trends" />;

  const pilot = meta.data.rca_stackers[0];
  const requested = first(query.asset)?.trim().replace(/^\/+|\/+$/g, "");
  const asset = requested || (pilot === undefined ? undefined : stackerPath(pilot));
  if (asset !== undefined && !inRcaScope(asset, meta.data.rca_stackers)) notFound();

  const tags = asset === undefined ? null : await getTags(user, asset);
  if (tags && !tags.ok) return <PlantUnavailable retryHref="/dashboard/plant/trends" />;
  const tagList = tags?.data ?? [];

  // Only tags that exist under the asset are charted, so a hand-edited URL can't reach data outside it.
  const known = new Set(tagList.map((info) => selectionKey(info.asset_path, info.tag)));
  const keys = (parseSelection(first(query.tags)) ?? defaultSelection(tagList)).filter((key) => known.has(key)).slice(0, MAX_TAGS);
  const range = parseRange(first(query.range));

  const bounds = windowBounds(meta.data.now, range);
  const initialSeries: Record<string, Points> = {};
  if (bounds && keys.length > 0) {
    const answers = await Promise.all(
      groupByAsset(keys).map(async ({ asset: path, tags: names }) => ({
        path,
        result: await getSeries(user, { asset: path, tags: names.join(","), start: bounds.start, end: bounds.end }),
      })),
    );
    for (const { path, result } of answers) {
      if (!result.ok) return <PlantUnavailable retryHref="/dashboard/plant/trends" />;
      Object.assign(initialSeries, normalizeSeries(path, result.data));
    }
  }

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          {pilot !== undefined ? <p className="text-sm text-muted-foreground">{stackerLabel(pilot)}</p> : null}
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
          key={`${asset}|${keys.join(",")}|${range}`}
          asset={asset}
          tags={tagList}
          initialKeys={keys}
          initialRange={range}
          initialSeries={initialSeries}
        />
      )}
    </div>
  );
}
