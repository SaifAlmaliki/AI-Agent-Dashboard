import type { Metadata } from "next";
import Link from "next/link";
import { AlarmJournal } from "@/components/plant/alarm-journal";
import { PlantUnavailable } from "@/components/plant/plant-unavailable";
import { ReadonlyBadge } from "@/components/plant/readonly-badge";
import { SourceBadge } from "@/components/plant/source-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { getAlarms, getMeta } from "@/lib/rca/client";
import { plantCopy, stackerLabel } from "@/lib/rca/copy";
import {
  JOURNAL_PATH,
  JOURNAL_Q_MAX,
  JOURNAL_STATIONS,
  JOURNAL_TYPES,
  journalApiParams,
  journalApiQuery,
  parseJournalParams,
} from "@/lib/rca/journal";
import type { SearchParam } from "@/lib/rca/search-params";
import { requireApiAuth } from "@/lib/session";

export const metadata: Metadata = { title: plantCopy.journal.title };

type Props = { searchParams: Promise<Record<string, SearchParam>> };

const copy = plantCopy.journal;
const FIELD = "flex flex-col gap-1.5";
const SELECT = "[&_select]:h-11 sm:[&_select]:h-8";

export default async function AlarmJournalPage({ searchParams }: Props) {
  const [params, auth] = await Promise.all([searchParams, requireApiAuth()]);
  const meta = await getMeta(auth);
  if (!meta.ok) return <PlantUnavailable retryHref={JOURNAL_PATH} />;

  const pilot = meta.data.rcaStackers[0];
  const query = parseJournalParams(params);
  const alarms = await getAlarms(auth, journalApiParams(query, pilot));
  if (!alarms.ok) return <PlantUnavailable retryHref={JOURNAL_PATH} />;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-muted-foreground">{plantCopy.stacker.eyebrow}</p>
          <h1 className="font-heading text-3xl font-semibold tracking-tight">{copy.title}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SourceBadge meta={meta.data} />
          <ReadonlyBadge />
        </div>
      </div>

      <form method="get" action={JOURNAL_PATH} aria-label={copy.filtersLabel} className="flex flex-wrap items-end gap-x-4 gap-y-3">
        {pilot === undefined ? null : (
          <div className={FIELD}>
            <Label htmlFor="journal-scope">{copy.scopeLabel}</Label>
            <NativeSelect id="journal-scope" name="scope" defaultValue={query.scope} className={SELECT}>
              <NativeSelectOption value="pilot">{stackerLabel(pilot)}</NativeSelectOption>
              <NativeSelectOption value="all">{copy.scopeAll}</NativeSelectOption>
            </NativeSelect>
          </div>
        )}
        <div className={FIELD}>
          <Label htmlFor="journal-station">{copy.stationLabel}</Label>
          <NativeSelect id="journal-station" name="station" defaultValue={query.station ?? ""} className={SELECT}>
            <NativeSelectOption value="">{copy.stationAll}</NativeSelectOption>
            {JOURNAL_STATIONS.map((code) => (
              <NativeSelectOption key={code} value={code}>
                {copy.station(code)}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className={FIELD}>
          <Label htmlFor="journal-type">{copy.typeLabel}</Label>
          <NativeSelect id="journal-type" name="type" defaultValue={query.type ?? ""} className={SELECT}>
            <NativeSelectOption value="">{copy.typeAll}</NativeSelectOption>
            {JOURNAL_TYPES.map((type) => (
              <NativeSelectOption key={type} value={type}>
                {copy.types[type]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className={FIELD}>
          <Label htmlFor="journal-hours">{copy.rangeLabel}</Label>
          <NativeSelect id="journal-hours" name="hours" defaultValue={String(query.hours)} className={SELECT}>
            {copy.ranges.map((range) => (
              <NativeSelectOption key={range.hours} value={String(range.hours)}>
                {range.label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className={`${FIELD} w-full sm:w-64`}>
          <Label htmlFor="journal-q">{copy.searchLabel}</Label>
          <Input
            id="journal-q"
            name="q"
            type="search"
            defaultValue={query.q ?? ""}
            maxLength={JOURNAL_Q_MAX}
            placeholder={copy.searchPlaceholder}
            className="h-11 sm:h-8"
          />
        </div>
        <Label className="min-h-11 sm:min-h-8">
          <Checkbox name="ignored" value="1" defaultChecked={query.showIgnored} />
          {copy.showIgnored}
        </Label>
        {/* An unticked checkbox sends nothing; this puts `ignored=0` after the ticked one's `1` (the first value wins). */}
        <input type="hidden" name="ignored" value="0" />
        <div className="flex items-center gap-2">
          <Button type="submit" className="min-h-11 sm:min-h-0">
            {copy.apply}
          </Button>
          <Link href={JOURNAL_PATH} className={buttonVariants({ variant: "outline", className: "min-h-11 sm:min-h-0" })}>
            {copy.reset}
          </Link>
        </div>
      </form>

      <AlarmJournal key={journalApiQuery(query, pilot)} initial={alarms.data} query={query} pilot={pilot} />
    </div>
  );
}
