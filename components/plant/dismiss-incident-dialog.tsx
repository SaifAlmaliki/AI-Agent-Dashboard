"use client"

import * as React from "react"
import { useRouter } from "next/navigation"

import { focusDismissedNote } from "@/components/plant/dismissed-note"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { plantCopy, reasonCounter } from "@/lib/rca/copy"
import { DISMISS_REASON_MAX, dismissOutcome, dismissReasonLength } from "@/lib/rca/incidents"
import { incidentPageGate } from "@/lib/rca/live-refresh"
import { cn } from "@/lib/utils"

const copy = plantCopy.incidents.dismiss

/**
 * "Dismiss" button and its dialog. The reason is required (1 to 500 characters once trimmed) and goes through the BFF's
 * one write route. Done: close, re-read the page and move focus to the "Dismissed by" note (the button is gone by then).
 * Someone was first (409): say so and keep the dialog open, because re-reading the page would remove it and the message
 * with it; the page is re-read when the dialog is closed, and focus moves to the "Dismissed by" note that appears.
 * Anything else: a message in the dialog, which stays open so the text isn't lost.
 *
 * While the dialog is open the page's live refresh is paused (`incidentPageGate`): a refresh that shows the incident as
 * dismissed would unmount the dialog under the user. If someone dismissed it meanwhile, the submit answers 409 and the
 * conflict message above appears.
 */
export function DismissIncidentDialog({ id }: { id: string }) {
  const router = useRouter()
  const fieldId = React.useId()
  const [open, setOpen] = React.useState(false)
  const [reason, setReason] = React.useState("")
  const [pending, setPending] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)
  const [conflicted, setConflicted] = React.useState(false)

  React.useEffect(() => (open ? incidentPageGate.pause() : undefined), [open])

  const length = dismissReasonLength(reason)
  const tooLong = length > DISMISS_REASON_MAX
  const valid = length >= 1 && !tooLong

  function onOpenChange(next: boolean) {
    if (pending) return
    if (next) {
      setReason("")
      setMessage(null)
      setConflicted(false)
    } else if (conflicted) {
      focusDismissedNote()
      router.refresh()
    }
    setOpen(next)
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!valid || pending) return
    setPending(true)
    setMessage(null)
    try {
      const response = await fetch(`/api/rca/incidents/${id}/dismiss`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: reason.trim() }),
      })
      const outcome = dismissOutcome(response.status)
      if (outcome === "done") {
        focusDismissedNote()
        setOpen(false)
        router.refresh()
      } else if (outcome === "conflict") {
        setMessage(copy.conflict)
        setConflicted(true)
      } else {
        setMessage(outcome === "signed-out" ? copy.signedOut : copy.failed)
      }
    } catch {
      setMessage(copy.failed)
    } finally {
      setPending(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger render={<Button variant="outline" className="min-h-11 sm:min-h-8" />}>{copy.button}</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="contents">
          <DialogHeader>
            <DialogTitle>{copy.title}</DialogTitle>
            <DialogDescription>{copy.description}</DialogDescription>
          </DialogHeader>

          <div className="grid gap-2">
            <Label htmlFor={fieldId}>{copy.reasonLabel}</Label>
            <Textarea
              id={fieldId}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder={copy.reasonPlaceholder}
              required
              aria-invalid={tooLong}
              aria-describedby={`${fieldId}-count`}
              disabled={pending}
            />
            <p id={`${fieldId}-count`} className={cn("text-xs tabular-nums text-muted-foreground", tooLong && "text-destructive")}>
              {reasonCounter(length, DISMISS_REASON_MAX)}
              {tooLong ? ` · ${copy.tooLong}` : null}
            </p>
          </div>

          {message === null ? null : (
            <p role="alert" className="text-sm text-destructive">
              {message}
            </p>
          )}

          <DialogFooter>
            <DialogClose render={<Button type="button" variant="outline" className="min-h-11 sm:min-h-8" disabled={pending} />}>
              {conflicted ? copy.close : copy.cancel}
            </DialogClose>
            <Button type="submit" variant="destructive" className="min-h-11 sm:min-h-8" disabled={!valid || pending || conflicted}>
              {pending ? copy.submitting : copy.submit}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
