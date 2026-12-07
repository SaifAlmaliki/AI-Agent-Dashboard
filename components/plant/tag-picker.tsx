"use client"

import * as React from "react"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import type { components } from "@/lib/rca/api-types"
import { plantCopy } from "@/lib/rca/copy"
import { MAX_TAGS, selectionKey, stationCode } from "@/lib/rca/trends"
import { cn } from "@/lib/utils"

type TagInfo = components["schemas"]["TagInfo"]

function formatValue(value: TagInfo["last_value"], unit: string | null): string {
  if (value === null) return plantCopy.stacker.noTagValue
  const text = typeof value === "number" ? String(Number(value.toFixed(3))) : String(value)
  return unit ? `${text} ${unit}` : text
}

type Station = { code: string; path: string; tags: TagInfo[] }

function groupByStation(tags: TagInfo[]): Station[] {
  const stations = new Map<string, Station>()
  for (const info of tags) {
    let station = stations.get(info.asset_path)
    if (!station) stations.set(info.asset_path, (station = { code: stationCode(info.asset_path), path: info.asset_path, tags: [] }))
    station.tags.push(info)
  }
  return [...stations.values()].sort((a, b) => a.path.localeCompare(b.path))
}

/**
 * Searchable list of the tags under the chosen asset, grouped by station, each with its last value. Click toggles a tag;
 * an eleventh pick is refused with a message. The caller owns the selection (and the URL).
 */
export const TagPicker = React.memo(function TagPicker({
  tags,
  selected,
  onChange,
}: {
  tags: TagInfo[]
  selected: string[]
  onChange: (keys: string[]) => void
}) {
  const stations = React.useMemo(() => groupByStation(tags), [tags])
  const selectedSet = React.useMemo(() => new Set(selected), [selected])
  const [message, setMessage] = React.useState("")

  const toggle = (key: string) => {
    if (selectedSet.has(key)) {
      setMessage("")
      onChange(selected.filter((item) => item !== key))
      return
    }
    if (selected.length >= MAX_TAGS) {
      setMessage(plantCopy.trends.tagLimitMessage)
      return
    }
    setMessage("")
    onChange([...selected, key])
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{plantCopy.trends.tagPickerLabel}</CardTitle>
        <CardDescription>
          {plantCopy.trends.tagsSelected.replace("{count}", String(selected.length)).replace("{max}", String(MAX_TAGS))}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        <Command className="border bg-transparent p-0">
          <CommandInput placeholder={plantCopy.trends.tagPickerPlaceholder} aria-label={plantCopy.trends.tagSearchLabel} />
          <CommandList className="max-h-80">
            <CommandEmpty>{plantCopy.trends.noTagMatch}</CommandEmpty>
            {stations.map((station) => (
              <CommandGroup key={station.path} heading={plantCopy.trends.stationGroup.replace("{code}", station.code)}>
                {station.tags.map((info) => {
                  const key = selectionKey(info.asset_path, info.tag)
                  const checked = selectedSet.has(key)
                  return (
                    <CommandItem
                      key={key}
                      value={key}
                      keywords={[info.tag, station.code]}
                      onSelect={() => toggle(key)}
                      data-checked={checked}
                      aria-checked={checked}
                    >
                      <span className={cn("min-w-0 flex-1 truncate font-mono text-xs", checked && "font-semibold")}>{info.tag}</span>
                      <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{formatValue(info.last_value, info.unit)}</span>
                    </CommandItem>
                  )
                })}
              </CommandGroup>
            ))}
          </CommandList>
        </Command>
        <p role="status" aria-live="polite" className={cn("min-h-5 text-sm", message ? "text-destructive" : "sr-only")}>
          {message}
        </p>
      </CardContent>
    </Card>
  )
})
