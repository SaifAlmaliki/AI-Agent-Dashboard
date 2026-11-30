import { z } from "zod";
import type { WidgetSize } from "@/lib/widgets/spec";

/**
 * Where a widget sits on its dashboard, in grid cells. Client-safe. The grid is 12 columns, and two rows make the height a
 * Small widget always had. A widget's drawn size (Small, Medium, Large) follows from its box, so its forms still fit.
 */

export const GRID_COLS = 12;
export const GRID_ROW_HEIGHT = 80;
export const GRID_GAP = 16;
/** Narrower than this, widgets stack in a simple grid and can't be dragged: there's no room to place them precisely. */
export const GRID_MIN_WIDTH = 860;

export const MIN_W = 2;
export const MIN_H = 2;
export const MAX_H = 8;

export type WidgetBox = { x: number; y: number; w: number; h: number };

export const SIZE_BOX: Record<WidgetSize, { w: number; h: number }> = {
  small: { w: 2, h: 2 },
  medium: { w: 4, h: 2 },
  large: { w: 4, h: 4 },
};

/** Named shapes for the layout panel. The first three are the classic sizes. */
export const BOX_PRESETS: { name: string; w: number; h: number }[] = [
  { name: "Small", w: 2, h: 2 },
  { name: "Medium", w: 4, h: 2 },
  { name: "Large", w: 4, h: 4 },
  { name: "Wide", w: 6, h: 2 },
  { name: "Tall", w: 3, h: 4 },
  { name: "Banner", w: 12, h: 2 },
];

/** Which of the three designs a box draws: wide enough for Medium, and big both ways for Large. */
export function sizeForBox({ w, h }: { w: number; h: number }): WidgetSize {
  if (w >= 4 && h >= 4) return "large";
  if (w >= 3) return "medium";
  return "small";
}

export const boxSchema = z.object({
  x: z.number().int().min(0).max(GRID_COLS - MIN_W),
  y: z.number().int().min(0).max(10_000),
  w: z.number().int().min(MIN_W).max(GRID_COLS),
  h: z.number().int().min(MIN_H).max(MAX_H),
});

export function clampBox(box: WidgetBox): WidgetBox {
  const w = Math.min(Math.max(Math.round(box.w), MIN_W), GRID_COLS);
  const h = Math.min(Math.max(Math.round(box.h), MIN_H), MAX_H);
  return { w, h, x: Math.min(Math.max(Math.round(box.x), 0), GRID_COLS - w), y: Math.max(Math.round(box.y), 0) };
}

export function readBox(raw: unknown): WidgetBox | null {
  const parsed = boxSchema.safeParse(raw);
  return parsed.success ? clampBox(parsed.data) : null;
}

const overlaps = (a: WidgetBox, b: WidgetBox) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** The first free spot a box fits in, reading rows top to bottom and left to right. */
export function findFreeSpot(taken: WidgetBox[], size: { w: number; h: number }): WidgetBox {
  const w = Math.min(size.w, GRID_COLS);
  for (let y = 0; ; y++) {
    for (let x = 0; x + w <= GRID_COLS; x++) {
      const box = { x, y, w, h: size.h };
      if (!taken.some((other) => overlaps(other, box))) return box;
    }
  }
}

/** Pushes a box down until it clears everything already taken. */
function settle(box: WidgetBox, taken: WidgetBox[]): WidgetBox {
  let next = box;
  for (;;) {
    const hits = taken.filter((other) => overlaps(other, next));
    if (hits.length === 0) return next;
    next = { ...next, y: Math.max(...hits.map((hit) => hit.y + hit.h)) };
  }
}

/**
 * Every widget's box, with no two overlapping. Saved ones keep theirs (pushed down if something else got there first),
 * unless the size picked elsewhere (the chat's menu) no longer matches it, which keeps the spot but takes that size's shape.
 * Locked widgets settle first, then `first`, so the widget the user just moved keeps the spot they gave it unless a locked one is there. Widgets without a box
 * (new, or from before layouts) take the first free spot.
 */
export function placeWidgets<T extends { id: string; size: WidgetSize; layout: WidgetBox | null; locked?: boolean }>(widgets: T[], first?: { id: string; box: WidgetBox }): Map<string, WidgetBox> {
  const placed = new Map<string, WidgetBox>();
  const taken: WidgetBox[] = [];
  const saved: { id: string; box: WidgetBox; locked: boolean }[] = [];
  const unplaced: T[] = [];
  for (const widget of widgets) {
    if (widget.id === first?.id) continue;
    if (!widget.layout) unplaced.push(widget);
    else saved.push({ id: widget.id, locked: !!widget.locked, box: sizeForBox(widget.layout) === widget.size ? widget.layout : clampBox({ ...widget.layout, ...SIZE_BOX[widget.size] }) });
  }
  // Locked widgets hold their spot, and everything else settles around them.
  saved.sort((a, b) => Number(b.locked) - Number(a.locked) || a.box.y - b.box.y || a.box.x - b.box.x);
  const lockedCount = saved.filter((item) => item.locked).length;
  const order = first ? [...saved.slice(0, lockedCount), { id: first.id, box: clampBox(first.box) }, ...saved.slice(lockedCount)] : saved;
  for (const { id, box } of order) {
    const settled = settle(box, taken);
    placed.set(id, settled);
    taken.push(settled);
  }
  for (const widget of unplaced) {
    const box = findFreeSpot(taken, SIZE_BOX[widget.size]);
    placed.set(widget.id, box);
    taken.push(box);
  }
  return placed;
}

export const sameBox = (a: WidgetBox | null | undefined, b: WidgetBox | null | undefined) => !!a && !!b && a.x === b.x && a.y === b.y && a.w === b.w && a.h === b.h;
