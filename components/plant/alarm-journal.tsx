"use client"

import * as React from "react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader } from "@/components/ui/empty"
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { plantCopy, stackerNumber } from "@/lib/rca/copy"
import type { JournalAlarm } from "@/lib/rca/incidents"
import { alarmKey, hasOlderAlarms, journalApiQuery, mergeAlarmPages, type JournalQuery } from "@/lib/rca/journal"
import { formatUtcTime } from "@/lib/rca/status"
import { cn } from "@/lib/utils"

const copy = plantCopy.journal

class RequestError extends Error {
  constructor(readonly status: number) {
    super(String(status))
  }
}

/**
 * The journal table: the server-rendered first page, then "Load older" through the BFF. The cursor is the last row's
 * `timestamp` exactly as received. One request at a time; an answer that arrives after the query changed (or the
 * component left) is dropped. Remount it (`key`) when the filter changes.
 */
export function AlarmJournal({ initial, query, pilot }: { initial: JournalAlarm[]; query: JournalQuery; pilot: number | undefined }) {
  const queryKey = journalApiQuery(query, pilot)
  const [alarms, setAlarms] = React.useState(initial)
  const [more, setMore] = React.useState(() => hasOlderAlarms(initial.length))
  const [loading, setLoading] = React.useState(false)
  const [failed, setFailed] = React.useState<"failed" | "signed-out" | null>(null)
  const busy = React.useRef(false)
  const activeKey = React.useRef(queryKey)
  const button = React.useRef<HTMLButtonElement>(null)
  const table = React.useRef<HTMLDivElement>(null)

  React.useEffect(() => {
    activeKey.current = queryKey
    return () => {
      activeKey.current = ""
    }
  }, [queryKey])

  const loadOlder = async () => {
    const last = alarms.at(-1)
    if (busy.current || last === undefined) return
    busy.current = true
    const askedFor = queryKey
    setLoading(true)
    setFailed(null)
    try {
      const response = await fetch(`/api/rca/alarms?${journalApiQuery(query, pilot, last.timestamp)}`, { cache: "no-store" })
      if (!response.ok) throw new RequestError(response.status)
      const page: unknown = await response.json()
      if (!Array.isArray(page)) throw new RequestError(502)
      if (activeKey.current !== askedFor) return
      const merged = mergeAlarmPages(alarms, page as JournalAlarm[])
      const hasMore = hasOlderAlarms(page.length) && merged.length > alarms.length
      // The button is about to go: keep a keyboard user's place in the table instead of letting focus fall to the page.
      if (!hasMore && document.activeElement === button.current) table.current?.focus()
      setAlarms(merged)
      setMore(hasMore)
    } catch (error) {
      if (activeKey.current === askedFor) setFailed(error instanceof RequestError && error.status === 401 ? "signed-out" : "failed")
    } finally {
      busy.current = false
      if (activeKey.current === askedFor) setLoading(false)
    }
  }

  if (alarms.length === 0) {
    return (
      <Empty className="border bg-card">
        <EmptyHeader>
          <EmptyDescription>{copy.empty}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  return (
    <div className="space-y-3">
      <div ref={table} tabIndex={-1} role="region" aria-label={copy.tableLabel} className="rounded-xl border bg-card outline-none focus-visible:ring-3 focus-visible:ring-ring">
        <Table>
          <TableCaption className="sr-only">{copy.tableLabel}</TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead>{copy.columns.time}</TableHead>
              <TableHead>{copy.columns.stacker}</TableHead>
              <TableHead>{copy.columns.station}</TableHead>
              <TableHead>{copy.columns.number}</TableHead>
              <TableHead>{copy.columns.type}</TableHead>
              <TableHead>{copy.columns.state}</TableHead>
              <TableHead>{copy.columns.text}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {alarms.map((alarm) => (
              <TableRow key={alarmKey(alarm)} className={cn(alarm.ignored && "text-muted-foreground")}>
                <TableCell className="tabular-nums">
                  <time dateTime={alarm.timestamp} title={alarm.timestamp}>
                    {formatUtcTime(alarm.timestamp, { seconds: true })}
                  </time>
                </TableCell>
                <TableCell className="tabular-nums">{stackerNumber(alarm.stacker)}</TableCell>
                <TableCell>{alarm.station}</TableCell>
                <TableCell className="tabular-nums">{alarm.alert_number}</TableCell>
                <TableCell>{copy.types[alarm.alert_type]}</TableCell>
                <TableCell>{copy.states[alarm.state]}</TableCell>
                <TableCell className="min-w-56 whitespace-normal">
                  {alarm.text}
                  {alarm.ignored ? (
                    <Badge variant="outline" className="ml-2 align-middle" title={copy.ignoredTitle(alarm.ignore_reason)}>
                      {copy.ignored}
                    </Badge>
                  ) : null}
                  {alarm.ignored && alarm.ignore_reason ? <span className="mt-1 block text-xs text-muted-foreground">{alarm.ignore_reason}</span> : null}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <p className="sr-only" aria-live="polite">
        {copy.shown(alarms.length)}
      </p>

      {failed ? (
        <p role="alert" className="text-sm text-destructive">
          {failed === "signed-out" ? copy.signedOut : copy.loadError}
        </p>
      ) : null}

      {more ? (
        <Button ref={button} type="button" variant="outline" className="min-h-11 sm:min-h-0" aria-disabled={loading} onClick={() => void loadOlder()}>
          {loading ? copy.loadingOlder : failed ? copy.retry : copy.loadOlder}
        </Button>
      ) : null}
    </div>
  )
}
