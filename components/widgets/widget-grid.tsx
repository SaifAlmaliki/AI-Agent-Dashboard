"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { X } from "lucide-react";
import GridLayout, { noCompactor, useContainerWidth, verticalCompactor, type Layout } from "react-grid-layout";
import { WidgetsEmptyState } from "@/components/dashboard/widgets-empty-state";
import { WidgetCustomizeDrawer, type CustomizeHandlers } from "@/components/widgets/customize/widget-customize-drawer";
import { useWidgets } from "@/components/widgets/use-widgets";
import { WidgetCard, type WidgetActions } from "@/components/widgets/widget-card";
import { cn } from "@/lib/utils";
import type { WidgetAppearance } from "@/lib/widgets/appearance";
import { handOffWidgetEdit } from "@/lib/widgets/edit-request";
import { findFreeSpot, GRID_COLS, GRID_GAP, GRID_MIN_WIDTH, GRID_ROW_HEIGHT, MAX_H, MIN_H, MIN_W, placeWidgets, SIZE_BOX, sizeForBox, type WidgetBox } from "@/lib/widgets/layout";
import type { WidgetRecord, WidgetSize } from "@/lib/widgets/spec";

/** Pressing on these never starts a drag, so menus, links and buttons inside a widget still work. */
const NO_DRAG = "button, a, input, textarea, select, [role=menuitem], [role=button], [data-no-drag]";

const STACK_CLASS: Record<WidgetSize, string> = { small: "col-span-1", medium: "col-span-2", large: "col-span-2 row-span-2" };

/**
 * The dashboard's widgets on a 12-column grid. Drag a widget to move it, or a corner to resize it; the grid snaps to
 * cells and moves other widgets aside so nothing overlaps. Every move is saved. On narrow screens they stack instead.
 */
export function WidgetGrid({ dashboardId, initial, firstAgentId, compact }: { dashboardId: string; initial: WidgetRecord[]; firstAgentId: string | null; compact: boolean }) {
  const router = useRouter();
  const { widgets, setSize, remove, refresh, place, customize, duplicate } = useWidgets({ dashboardId }, initial);
  const { width, containerRef, mounted } = useContainerWidth({ initialWidth: 1200 });
  const [customizingId, setCustomizingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<WidgetAppearance | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  /** True while a drag or resize is under way, when the grid's interim layouts aren't worth saving. */
  const interacting = useRef(false);

  const boxes = useMemo(() => placeWidgets(widgets), [widgets]);
  const layout: Layout = useMemo(
    () =>
      widgets.map((widget) => {
        const box = boxes.get(widget.id)!;
        return { i: widget.id, ...box, minW: MIN_W, minH: MIN_H, maxH: MAX_H, static: widget.locked };
      }),
    [widgets, boxes],
  );

  // Widgets without a saved box (new ones, or from before layouts) are saved where they were placed, once each, so a
  // failing save doesn't retry on every poll.
  const placedOnce = useRef(new Set<string>());
  useEffect(() => {
    const fresh = widgets.filter((widget) => !widget.layout && !placedOnce.current.has(widget.id));
    if (fresh.length === 0) return;
    for (const widget of fresh) placedOnce.current.add(widget.id);
    void place(boxes);
  }, [widgets, boxes, place]);

  const commit = useCallback(
    (next: Layout) => {
      void place(new Map(next.map(({ i, x, y, w, h }) => [i, { x, y, w, h }])));
    },
    [place],
  );

  /** Puts one widget in a box, and settles the rest around it. */
  const move = useCallback(
    (id: string, box: WidgetBox) => {
      void place(placeWidgets(widgets, { id, box }));
    },
    [widgets, place],
  );

  const actions: WidgetActions = {
    setSize: (id, size) => {
      const box = boxes.get(id);
      if (!box) return setSize(id, size);
      move(id, { ...box, ...SIZE_BOX[size], x: Math.min(box.x, GRID_COLS - SIZE_BOX[size].w) });
    },
    remove,
    refresh,
    // Edits happen in the widget's agent's chat, where the user can see the change and talk it over.
    edit: (widget, request) => {
      handOffWidgetEdit(widget, request);
      router.push(`/dashboard/agents/${widget.agentId}`);
    },
    customize: (widget) => setCustomizingId(widget.id),
    duplicate: async (widget) => {
      const source = boxes.get(widget.id) ?? SIZE_BOX[widget.size];
      const error = await duplicate(widget.id, findFreeSpot([...boxes.values()], { w: source.w, h: source.h }));
      setNotice(error);
    },
    setLocked: (widget, locked) => void customize(widget.id, { locked }),
  };

  const customizing = widgets.find((widget) => widget.id === customizingId) ?? null;
  const preview = useCallback((appearance: WidgetAppearance | null) => setDraft(appearance), []);
  const handlers: CustomizeHandlers = {
    preview,
    save: async (appearance) => (customizing ? customize(customizing.id, { appearance }) : false),
    move: (box) => customizing && move(customizing.id, box),
    setLocked: (locked) => customizing && void customize(customizing.id, { locked }),
    duplicate: () => customizing && void actions.duplicate!(customizing),
    refresh: () => customizing && refresh(customizing.id),
  };

  // The drawer closes if its widget is deleted, here or elsewhere.
  useEffect(() => {
    if (customizingId && !customizing) {
      setCustomizingId(null);
      setDraft(null);
    }
  }, [customizingId, customizing]);

  if (widgets.length === 0) return <WidgetsEmptyState firstAgentId={firstAgentId} />;

  const card = (widget: WidgetRecord, size: WidgetSize) => {
    const active = widget.id === customizingId;
    return (
      <div
        data-widget-cell=""
        className={cn("h-full transition-shadow", active && "ring-2 ring-primary ring-offset-2 ring-offset-background")}
        style={{ borderRadius: (active && draft ? draft : widget.appearance).radius }}
      >
        <WidgetCard widget={widget} shownSize={size} actions={actions} appearance={active && draft ? draft : undefined} showAgentLink />
      </div>
    );
  };

  // Sorted by position, so the stacked view reads in the same order as the grid.
  const ordered = [...widgets].sort((a, b) => {
    const [boxA, boxB] = [boxes.get(a.id)!, boxes.get(b.id)!];
    return boxA.y - boxB.y || boxA.x - boxB.x;
  });
  const rows = Math.max(...[...boxes.values()].map((box) => box.y + box.h));

  return (
    <>
      {notice && (
        <div role="status" className="flex items-center gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          <span className="min-w-0 flex-1">{notice}</span>
          <button type="button" aria-label="Dismiss" onClick={() => setNotice(null)} className="rounded-md p-1 hover:bg-destructive/10">
            <X aria-hidden className="size-4" />
          </button>
        </div>
      )}
      <div ref={containerRef} className="min-w-0">
        {!mounted ? (
          // Holds the grid's height until it's measured, so the page doesn't jump.
          <div aria-hidden style={{ height: rows * GRID_ROW_HEIGHT + (rows - 1) * GRID_GAP }} />
        ) : width < GRID_MIN_WIDTH ? (
          <div className="grid auto-rows-[11rem] grid-flow-dense grid-cols-2 gap-4 md:grid-cols-4">
            {ordered.map((widget) => (
              <div key={widget.id} className={cn("min-w-0", STACK_CLASS[widget.size])}>
                {card(widget, widget.size)}
              </div>
            ))}
          </div>
        ) : (
          <GridLayout
            className="widget-grid"
            width={width}
            layout={layout}
            gridConfig={{ cols: GRID_COLS, rowHeight: GRID_ROW_HEIGHT, margin: [GRID_GAP, GRID_GAP], containerPadding: [0, 0] }}
            dragConfig={{ enabled: true, cancel: NO_DRAG, threshold: 6 }}
            resizeConfig={{ enabled: true, handles: ["se", "sw", "ne", "nw"] }}
            compactor={compact ? verticalCompactor : noCompactor}
            onDragStart={() => {
              interacting.current = true;
            }}
            onDragStop={(next) => {
              interacting.current = false;
              commit(next);
            }}
            onResizeStart={() => {
              interacting.current = true;
            }}
            onResizeStop={(next) => {
              interacting.current = false;
              commit(next);
            }}
            // Compaction can move widgets without a drag, such as when auto-arrange is turned on.
            onLayoutChange={(next) => {
              if (!interacting.current) commit(next);
            }}
          >
            {widgets.map((widget) => (
              <div key={widget.id} className={cn(widget.id === customizingId && "z-10")}>
                {card(widget, sizeForBox(boxes.get(widget.id)!))}
              </div>
            ))}
          </GridLayout>
        )}
      </div>
      <WidgetCustomizeDrawer
        widget={customizing}
        box={customizing ? (boxes.get(customizing.id) ?? null) : null}
        onClose={() => {
          setCustomizingId(null);
          setDraft(null);
        }}
        handlers={handlers}
      />
    </>
  );
}
