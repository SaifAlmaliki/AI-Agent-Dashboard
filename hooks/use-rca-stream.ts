"use client"

import * as React from "react"

import {
  applyStreamMessage,
  initialStreamData,
  parseStreamMessage,
  streamUrl,
  type SourceMode,
  type StackerState,
  type StreamData,
  type StreamMessage,
  type TagPoint,
} from "@/lib/rca/stream"

export type { StreamMessage } from "@/lib/rca/stream"

const MIN_BACKOFF_MS = 1000
const MAX_BACKOFF_MS = 30_000
const HIDDEN_PAUSE_MS = 60_000
const FLUSH_MS = 150

const EMPTY = initialStreamData()

export type RcaStream = {
  connected: boolean
  /** True once the server refused the token (signed out). The hook doesn't retry. */
  signedOut: boolean
  states: Map<number, StackerState>
  lastTags: Map<string, TagPoint>
  sourceMode: SourceMode | null
  /** Raw messages, including `lagged`, alarms and mode changes. Doesn't cause renders. */
  subscribe: (fn: (msg: StreamMessage) => void) => () => void
}

/**
 * The live WebSocket to rca-api. Asks the server for a fresh 60 s token before every connection,
 * reconnects with a 1 → 30 s backoff, and pauses after the tab has been hidden for a minute.
 * State changes are applied to the data at once but handed to React every 150 ms at most.
 */
export function useRcaStream({ assets }: { assets?: string[] } = {}): RcaStream {
  const [data, setData] = React.useState<StreamData>(EMPTY)
  const [connected, setConnected] = React.useState(false)
  const [signedOut, setSignedOut] = React.useState(false)
  const subscribers = React.useRef(new Set<(msg: StreamMessage) => void>())
  const assetsKey = (assets ?? []).join(",")

  const subscribe = React.useCallback((fn: (msg: StreamMessage) => void) => {
    subscribers.current.add(fn)
    return () => {
      subscribers.current.delete(fn)
    }
  }, [])

  React.useEffect(() => {
    const assetList = assetsKey === "" ? [] : assetsKey.split(",")
    const listeners = subscribers.current
    let latest = EMPTY
    let shown = EMPTY
    let flushTimer: ReturnType<typeof setTimeout> | undefined
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let hiddenTimer: ReturnType<typeof setTimeout> | undefined
    let socket: WebSocket | null = null
    let controller: AbortController | null = null
    let backoff = MIN_BACKOFF_MS
    let attempt = 0
    let paused = false
    let disposed = false

    setData(EMPTY)
    setSignedOut(false)

    const flush = () => {
      flushTimer = undefined
      if (latest !== shown) {
        shown = latest
        setData(latest)
      }
    }

    const handleMessage = (raw: string) => {
      const msg = parseStreamMessage(raw)
      if (!msg) return
      if (msg.type === "hello") backoff = MIN_BACKOFF_MS
      const next = applyStreamMessage(latest, msg)
      if (next !== latest) {
        latest = next
        flushTimer ??= setTimeout(flush, FLUSH_MS)
      }
      for (const fn of listeners) {
        try {
          fn(msg)
        } catch {
          // One failing subscriber must not stop the others or the stream.
        }
      }
    }

    const closeSocket = () => {
      attempt += 1
      controller?.abort()
      controller = null
      clearTimeout(retryTimer)
      const old = socket
      socket = null
      if (old) old.close()
      setConnected(false)
    }

    const scheduleRetry = () => {
      if (disposed || paused) return
      const delay = backoff
      backoff = Math.min(backoff * 2, MAX_BACKOFF_MS)
      retryTimer = setTimeout(() => void connect(), delay)
    }

    const connect = async () => {
      if (disposed || paused) return
      const mine = ++attempt
      const abort = new AbortController()
      controller = abort
      try {
        const res = await fetch("/api/rca/stream-token", { cache: "no-store", signal: abort.signal })
        if (mine !== attempt) return
        if (res.status === 401) {
          setSignedOut(true)
          return
        }
        if (!res.ok) return scheduleRetry()
        const body: unknown = await res.json()
        if (mine !== attempt) return
        const token = (body as { token?: unknown } | null)?.token
        const url = (body as { url?: unknown } | null)?.url
        if (typeof token !== "string" || typeof url !== "string") return scheduleRetry()

        const ws = new WebSocket(streamUrl(url, token, assetList))
        socket = ws
        ws.onopen = () => {
          if (socket === ws) setConnected(true)
        }
        ws.onmessage = (event) => {
          if (socket === ws && typeof event.data === "string") handleMessage(event.data)
        }
        ws.onclose = () => {
          if (socket !== ws) return
          socket = null
          setConnected(false)
          scheduleRetry()
        }
      } catch {
        if (mine === attempt) scheduleRetry()
      }
    }

    const onVisibilityChange = () => {
      if (document.visibilityState === "hidden") {
        hiddenTimer ??= setTimeout(() => {
          hiddenTimer = undefined
          paused = true
          closeSocket()
        }, HIDDEN_PAUSE_MS)
        return
      }
      clearTimeout(hiddenTimer)
      hiddenTimer = undefined
      if (paused) {
        paused = false
        backoff = MIN_BACKOFF_MS
        void connect()
      }
    }

    document.addEventListener("visibilitychange", onVisibilityChange)
    if (document.visibilityState === "hidden") onVisibilityChange()
    void connect()

    return () => {
      disposed = true
      document.removeEventListener("visibilitychange", onVisibilityChange)
      clearTimeout(hiddenTimer)
      clearTimeout(flushTimer)
      closeSocket()
    }
  }, [assetsKey])

  return {
    connected,
    signedOut,
    states: data.states,
    lastTags: data.lastTags,
    sourceMode: data.sourceMode,
    subscribe,
  }
}
