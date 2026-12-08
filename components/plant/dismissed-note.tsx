"use client"

import * as React from "react"

// The dismiss dialog unmounts when the page re-renders as dismissed (its trigger is gone), so keyboard focus has nowhere
// to return to. This note takes it instead. Module state, because the dialog and the note are separate components and the
// note only exists after the refresh lands.
let current: HTMLElement | null = null
let wanted = false
let expiry: ReturnType<typeof setTimeout> | undefined

function stopWanting() {
  wanted = false
  clearTimeout(expiry)
}

function flush() {
  if (wanted && current !== null) {
    current.focus()
    stopWanting()
  }
}

/**
 * Ask for focus to move to the "Dismissed by" note: now if it is on the page, otherwise when it appears (within 10 s).
 * One timer: a newer request replaces the older one's, so an old request can't cancel a later one.
 */
export function focusDismissedNote() {
  wanted = true
  flush()
  if (!wanted) return
  clearTimeout(expiry)
  expiry = setTimeout(stopWanting, 10_000)
}

/** The "Dismissed by {name} at {time}: {reason}" line. Focusable by script only (`tabIndex={-1}`). */
export function DismissedNote({ children }: { children: React.ReactNode }) {
  const ref = React.useCallback((node: HTMLParagraphElement | null) => {
    current = node
    if (node !== null) flush()
  }, [])
  return (
    <p
      ref={ref}
      id="incident-dismissed-note"
      tabIndex={-1}
      className="rounded-lg border bg-card p-3 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring"
    >
      {children}
    </p>
  )
}
