"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { WIDGETS_CHANGED_EVENT } from "@/components/schedules/api";
import type { WidgetAppearance } from "@/lib/widgets/appearance";
import { sameBox, sizeForBox, type WidgetBox } from "@/lib/widgets/layout";
import type { WidgetRecord, WidgetSize } from "@/lib/widgets/spec";

export type WidgetCustomization = { appearance?: WidgetAppearance | null; locked?: boolean };

/** Often enough that a finished scheduled run shows up soon after. Each poll also catches up overdue widgets. */
const POLL_MS = 30_000;
const POLL_WHILE_UPDATING_MS = 4_000;

/** Live widgets for one dashboard or agent. New data arrives by polling, and changes the user makes show at once. */
export function useWidgets(scope: { agentId: string } | { dashboardId: string }, initial: WidgetRecord[]) {
  const [widgets, setWidgets] = useState(initial);
  const query = new URLSearchParams(scope).toString();
  /** Bumped by every change the user makes, so a slower poll that started before it can't undo it on screen. */
  const edits = useRef(0);
  const dashboardId = "dashboardId" in scope ? scope.dashboardId : null;
  /** The widgets as last drawn, for working out what a layout change moved. */
  const latest = useRef(widgets);
  useEffect(() => {
    latest.current = widgets;
  }, [widgets]);

  const reload = useCallback(async () => {
    const started = edits.current;
    const response = await fetch(`/api/widgets?${query}`, { cache: "no-store" }).catch(() => undefined);
    if (!response?.ok || started !== edits.current) return;
    const body: { widgets: WidgetRecord[] } = await response.json();
    setWidgets(body.widgets);
  }, [query]);

  const updating = widgets.some((widget) => widget.refreshing);
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible") void reload();
    };
    refresh();
    const timer = setInterval(refresh, updating ? POLL_WHILE_UPDATING_MS : POLL_MS);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [reload, updating]);

  // The Scheduling panel and this hook don't share state, so a change there says so here.
  useEffect(() => {
    const changed = () => void reload();
    window.addEventListener(WIDGETS_CHANGED_EVENT, changed);
    return () => window.removeEventListener(WIDGETS_CHANGED_EVENT, changed);
  }, [reload]);

  const setSize = useCallback(
    async (id: string, size: WidgetSize) => {
      edits.current++;
      setWidgets((current) => current.map((widget) => (widget.id === id ? { ...widget, size } : widget)));
      const response = await fetch(`/api/widgets/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ size }),
      }).catch(() => undefined);
      edits.current++;
      if (!response?.ok) void reload();
    },
    [reload],
  );

  const remove = useCallback(
    async (id: string) => {
      edits.current++;
      setWidgets((current) => current.filter((widget) => widget.id !== id));
      const response = await fetch(`/api/widgets/${id}`, { method: "DELETE" }).catch(() => undefined);
      edits.current++;
      // If that failed, the widget is still there, and showing it again is the truth.
      if (!response?.ok) void reload();
    },
    [reload],
  );

  const refresh = useCallback(
    async (id: string) => {
      edits.current++;
      setWidgets((current) => current.map((widget) => (widget.id === id ? { ...widget, refreshing: true, syncError: null } : widget)));
      await fetch(`/api/widgets/${id}/refresh`, { method: "POST" }).catch(() => undefined);
      edits.current++;
      void reload();
    },
    [reload],
  );

  /**
   * Puts widgets in new boxes, as the grid settled them after a drag or resize. Only boxes that changed are saved, with
   * the size each one now draws at. Dashboard only: the boxes belong to it.
   */
  const place = useCallback(
    async (boxes: Map<string, WidgetBox>) => {
      if (!dashboardId) return;
      const changed = latest.current.flatMap((widget) => {
        const box = boxes.get(widget.id);
        return box && !sameBox(box, widget.layout) ? [{ id: widget.id, box }] : [];
      });
      if (changed.length === 0) return;
      const moved = new Map(changed.map(({ id, box }) => [id, box]));
      edits.current++;
      setWidgets((current) =>
        current.map((widget) => {
          const box = moved.get(widget.id);
          return box ? { ...widget, layout: box, size: sizeForBox(box) } : widget;
        }),
      );
      const response = await fetch(`/api/dashboards/${dashboardId}/layout`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: changed }),
      }).catch(() => undefined);
      edits.current++;
      if (!response?.ok) void reload();
    },
    [dashboardId, reload],
  );

  /** Saves restyling or a lock. Returns whether it was saved, so the drawer can stay open on a failure. */
  const customize = useCallback(
    async (id: string, change: WidgetCustomization): Promise<boolean> => {
      edits.current++;
      setWidgets((current) =>
        current.map((widget) => (widget.id === id ? { ...widget, ...(change.locked !== undefined && { locked: change.locked }), ...(change.appearance !== undefined && change.appearance !== null && { appearance: change.appearance }) } : widget)),
      );
      const response = await fetch(`/api/widgets/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(change),
      }).catch(() => undefined);
      edits.current++;
      if (!response?.ok) {
        void reload();
        return false;
      }
      const body: { widget?: WidgetRecord } = await response.json().catch(() => ({}));
      if (body.widget) setWidgets((current) => current.map((widget) => (widget.id === id ? { ...body.widget!, refreshing: widget.refreshing } : widget)));
      return true;
    },
    [reload],
  );

  /** Copies a widget into `layout`, right after the original in the list. Returns an error message if it was refused. */
  const duplicate = useCallback(async (id: string, layout: WidgetBox | null): Promise<string | null> => {
    edits.current++;
    const response = await fetch(`/api/widgets/${id}/duplicate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ layout }),
    }).catch(() => undefined);
    edits.current++;
    const body: { widget?: WidgetRecord; error?: string } = (await response?.json().catch(() => ({}))) ?? {};
    if (!response?.ok || !body.widget) return body.error ?? "That didn't go through. Please try again.";
    const copy = body.widget;
    setWidgets((current) => {
      const at = current.findIndex((widget) => widget.id === id);
      return at < 0 ? [copy, ...current] : [...current.slice(0, at + 1), copy, ...current.slice(at + 1)];
    });
    return null;
  }, []);

  const add = useCallback((widget: WidgetRecord) => {
    edits.current++;
    // An edited widget stays where it is.
    setWidgets((current) => (current.some(({ id }) => id === widget.id) ? current.map((item) => (item.id === widget.id ? widget : item)) : [widget, ...current]));
  }, []);

  return { widgets, setSize, remove, refresh, add, reload, place, customize, duplicate };
}
