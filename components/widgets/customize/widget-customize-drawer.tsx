"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { formatDistanceToNowStrict } from "date-fns";
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  ArrowUpToLine,
  CalendarClock,
  Clock,
  Copy,
  Heading,
  Image as ImageIcon,
  LayoutGrid,
  LoaderCircle,
  Lock,
  LockOpen,
  Move,
  Paintbrush,
  RefreshCw,
  RotateCcw,
  Type,
  TriangleAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { notifyWidgetsChanged, saveWidgetSchedule } from "@/components/schedules/api";
import { WidgetScheduleDialog } from "@/components/schedules/schedule-dialog";
import { BackgroundPicker, ColorPicker, FieldRow, Section, Segmented, SliderField, SwitchRow } from "@/components/widgets/customize/controls";
import { WidgetFace } from "@/components/widgets/widget-face";
import { describeRule, ruleFrequency } from "@/lib/schedules/rule";
import { cn } from "@/lib/utils";
import { DEFAULT_WIDGET_APPEARANCE, isDefaultAppearance, SHADOW_LABELS, TEXT_PRESETS, WIDGET_SHADOWS, type Alignment, type FontFamily, type TitleWeight, type WidgetAppearance, type WidgetShadow } from "@/lib/widgets/appearance";
import { BOX_PRESETS, GRID_COLS, MAX_H, MIN_H, MIN_W, sizeForBox, type WidgetBox } from "@/lib/widgets/layout";
import type { WidgetRecord } from "@/lib/widgets/spec";

export type CustomizeHandlers = {
  /** Shows a draft on the dashboard while the drawer is open; null clears it. */
  preview: (appearance: WidgetAppearance | null) => void;
  /** Saves the restyling (null resets it). False keeps the drawer open. */
  save: (appearance: WidgetAppearance | null) => Promise<boolean>;
  /** Layout changes apply at once, like a drag would. */
  move: (box: WidgetBox) => void;
  setLocked: (locked: boolean) => void;
  duplicate: () => void;
  refresh: () => void;
};

/** About the size of a grid cell on a typical screen, for drawing the preview at the widget's real proportions. */
const PREVIEW_COL = 84;
const PREVIEW_ROW = 80;
const PREVIEW_GAP = 16;
const PREVIEW_HEIGHT = 176;
const PREVIEW_INSET = 20;

/** The widget drawn at its box's proportions, scaled to fit whatever room the drawer has. */
function Preview({ widget, box, appearance }: { widget: WidgetRecord; box: WidgetBox; appearance: WidgetAppearance }) {
  const frame = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(360);
  useEffect(() => {
    const node = frame.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => setRoom(entry.contentRect.width));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const width = box.w * PREVIEW_COL + (box.w - 1) * PREVIEW_GAP;
  const height = box.h * PREVIEW_ROW + (box.h - 1) * PREVIEW_GAP;
  const scale = Math.min(1, Math.max(room - PREVIEW_INSET * 2, 40) / width, (PREVIEW_HEIGHT - PREVIEW_INSET * 2) / height);
  return (
    <div ref={frame} className="flex items-center justify-center overflow-hidden rounded-2xl border bg-muted/50 bg-dots" style={{ height: PREVIEW_HEIGHT }}>
      <div className="shrink-0" style={{ width: width * scale, height: height * scale }}>
        <div
          style={{
            width,
            height,
            transform: `scale(${scale})`,
            transformOrigin: "top left",
          }}
        >
          <WidgetFace
            title={widget.title}
            look={widget.design}
            data={widget.data}
            size={sizeForBox(box)}
            appearance={appearance}
            interactive={false}
            status={{
              updatedAt: widget.dataUpdatedAt,
              refreshing: widget.refreshing,
              error: widget.syncError,
            }}
          />
        </div>
      </div>
    </div>
  );
}

/** A tiny drawing of a box's shape, for the size presets. */
function ShapeIcon({ w, h }: { w: number; h: number }) {
  const scale = 26 / Math.max(w * 2, h * 2.2);
  return (
    <span className="flex size-7 items-center justify-center">
      <span
        className="rounded-[3px] border-[1.5px] border-current bg-current/15"
        style={{
          width: Math.max(w * 2 * scale, 6),
          height: Math.max(h * 2.2 * scale, 6),
        }}
      />
    </span>
  );
}

const SHADOW_OPTIONS = WIDGET_SHADOWS.map((value) => ({
  value,
  label: SHADOW_LABELS[value],
}));
const BORDER_OPTIONS = [
  { value: "theme", label: "Default", width: null },
  { value: "0", label: "None", width: 0 },
  { value: "1", label: "Thin", width: 1 },
  { value: "2", label: "Medium", width: 2 },
  { value: "3", label: "Thick", width: 3 },
] as const;
const ALIGN_OPTIONS: { value: Alignment; label: ReactNode; title: string }[] = [
  { value: "start", label: <AlignLeft aria-hidden />, title: "Left" },
  { value: "center", label: <AlignCenter aria-hidden />, title: "Center" },
  { value: "end", label: <AlignRight aria-hidden />, title: "Right" },
];
const FONT_OPTIONS: { value: FontFamily; label: ReactNode; title: string }[] = [
  {
    value: "sans",
    label: <span className="font-sans">Sans</span>,
    title: "Sans serif",
  },
  {
    value: "serif",
    label: <span style={{ fontFamily: "ui-serif, Georgia, serif" }}>Serif</span>,
    title: "Serif",
  },
  {
    value: "mono",
    label: <span className="font-mono">Mono</span>,
    title: "Monospace",
  },
];
const WEIGHT_OPTIONS: { value: TitleWeight; label: ReactNode }[] = [
  { value: "medium", label: <span className="font-medium">Medium</span> },
  { value: "semibold", label: <span className="font-semibold">Semi</span> },
  { value: "bold", label: <span className="font-bold">Bold</span> },
  { value: "extrabold", label: <span className="font-extrabold">Heavy</span> },
];

function ToggleChip({ pressed, onChange, children, label }: { pressed: boolean; onChange: (pressed: boolean) => void; children: ReactNode; label: string }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      aria-label={label}
      title={label}
      onClick={() => onChange(!pressed)}
      className={cn("flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border text-xs font-medium transition-colors", pressed ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground")}
    >
      {children}
    </button>
  );
}

/** Each tab is a stack of sections with a rule between them. */
const PANEL = "flex flex-col divide-y [&>*]:py-5 [&>*:last-child]:pb-0";

const TABS = [
  { value: "layout", label: "Layout", icon: LayoutGrid },
  { value: "style", label: "Style", icon: Paintbrush },
  { value: "text", label: "Text", icon: Type },
  { value: "header", label: "Header", icon: Heading },
  { value: "updates", label: "Updates", icon: RefreshCw },
] as const;

/**
 * The right-hand drawer for restyling one widget. Style changes are a draft, shown live on the dashboard and here, and saved
 * only with Save. Layout, lock, copy and update actions take effect at once, the same as doing them on the grid.
 */
export function WidgetCustomizeDrawer({ widget, box, onClose, handlers }: { widget: WidgetRecord | null; box: WidgetBox | null; onClose: () => void; handlers: CustomizeHandlers }) {
  // Keeps the last widget so the drawer still has content while it slides out.
  const [shown, setShown] = useState<{
    widget: WidgetRecord;
    box: WidgetBox;
  } | null>(null);
  useEffect(() => {
    if (widget && box) setShown({ widget, box });
  }, [widget, box]);
  const open = !!widget;

  const [draft, setDraft] = useState<WidgetAppearance>(DEFAULT_WIDGET_APPEARANCE);
  const [tab, setTab] = useState<string>("style");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const [scheduling, setScheduling] = useState(false);
  const [pausing, setPausing] = useState(false);
  const widgetId = widget?.id;

  // A new widget starts from its saved look. Polls that change other fields don't reset the draft.
  useEffect(() => {
    if (!widget) return;
    setDraft(widget.appearance);
    setError(undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [widgetId]);

  const { preview } = handlers;
  useEffect(() => {
    if (open) preview(draft);
  }, [open, draft, preview]);

  if (!shown) return null;
  const current = widget ?? shown.widget;
  const currentBox = box ?? shown.box;
  const dirty = JSON.stringify(draft) !== JSON.stringify(current.appearance);
  const set = <K extends keyof WidgetAppearance>(key: K, value: WidgetAppearance[K]) => setDraft((previous) => ({ ...previous, [key]: value }));

  const close = () => {
    handlers.preview(null);
    onClose();
  };

  const save = async () => {
    setSaving(true);
    setError(undefined);
    const ok = await handlers.save(isDefaultAppearance(draft) ? null : draft);
    setSaving(false);
    if (ok) close();
    else setError("Couldn't save these changes. Please try again.");
  };

  const pauseUpdates = async (enabled: boolean) => {
    setPausing(true);
    const result = await saveWidgetSchedule(current.id, { enabled });
    setPausing(false);
    if (result.ok) notifyWidgetsChanged();
    else setError(result.message);
  };

  const borderValue = draft.borderWidth === null ? "theme" : String(draft.borderWidth);

  const locked = current.locked;
  const sizeName = BOX_PRESETS.find((preset) => preset.w === currentBox.w && preset.h === currentBox.h)?.name ?? "Custom";
  const resize = (w: number, h: number) =>
    !locked &&
    handlers.move({
      ...currentBox,
      w,
      h,
      x: Math.min(currentBox.x, GRID_COLS - w),
    });

  return (
    <Sheet open={open} onOpenChange={(next) => !next && close()} disablePointerDismissal={dirty}>
      <SheetContent side="right" overlayClassName="bg-transparent supports-backdrop-filter:backdrop-blur-none" className="w-full gap-0 p-0 data-[side=right]:sm:max-w-[420px]">
        <SheetHeader className="flex-row items-center gap-3 border-b px-5 py-3.5 pr-14">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Paintbrush aria-hidden className="size-4" />
          </span>
          <div className="min-w-0 flex-1">
            <SheetTitle className="text-sm font-semibold leading-tight">Customize widget</SheetTitle>
            <SheetDescription className="truncate text-xs">{current.title}</SheetDescription>
          </div>
        </SheetHeader>

        <div className="flex flex-col gap-2.5 border-b px-5 py-4">
          <Preview widget={current} box={currentBox} appearance={draft} />
          <div className="flex items-center gap-1">
            <span className="mr-auto flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
              {locked && <Lock aria-hidden className="size-3.5 text-primary" />}
              <span className="font-medium text-foreground">{sizeName}</span>
              <span className="font-mono text-[11px] tabular-nums">
                {currentBox.w}×{currentBox.h}
              </span>
            </span>
            <Button variant="ghost" size="xs" onClick={handlers.duplicate}>
              <Copy />
              Duplicate
            </Button>
            <Button variant="ghost" size="xs" aria-pressed={locked} onClick={() => handlers.setLocked(!locked)} className={cn(locked && "bg-primary/10 text-primary hover:bg-primary/15 hover:text-primary")}>
              {locked ? <Lock /> : <LockOpen />}
              {locked ? "Locked" : "Lock"}
            </Button>
            <Button variant="ghost" size="xs" disabled={isDefaultAppearance(draft)} onClick={() => setDraft(DEFAULT_WIDGET_APPEARANCE)} title="Back to the design as it was picked">
              <RotateCcw />
              Reset
            </Button>
          </div>
        </div>

        <Tabs value={tab} onValueChange={(value) => setTab(String(value))} className="min-h-0 flex-1 gap-0">
          <div className="border-b px-5 py-3">
            <TabsList className="grid h-auto w-full grid-cols-5 gap-1 rounded-xl p-1 group-data-horizontal/tabs:h-auto">
              {TABS.map(({ value, label, icon: Icon }) => (
                <TabsTrigger key={value} value={value} className="h-auto min-w-0 flex-col gap-1 rounded-lg px-0.5 py-1.5 text-[11px] leading-none">
                  <Icon aria-hidden className="size-4" />
                  <span className="truncate">{label}</span>
                </TabsTrigger>
              ))}
            </TabsList>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-6">
            <TabsContent value="layout" className={PANEL}>
              {locked && (
                <div>
                  <div className="flex items-center gap-3 rounded-xl border border-primary/25 bg-primary/5 px-3 py-2.5">
                    <Lock aria-hidden className="size-4 shrink-0 text-primary" />
                    <p className="min-w-0 flex-1 text-xs text-muted-foreground">This widget is locked, so it can&apos;t be moved or resized.</p>
                    <Button variant="outline" size="xs" onClick={() => handlers.setLocked(false)}>
                      <LockOpen />
                      Unlock
                    </Button>
                  </div>
                </div>
              )}
              <Section title="Size" description="Applies on the dashboard right away. You can also drag any corner.">
                <div className="grid grid-cols-3 gap-2">
                  {BOX_PRESETS.map((preset) => {
                    const active = preset.w === currentBox.w && preset.h === currentBox.h;
                    return (
                      <button
                        key={preset.name}
                        type="button"
                        aria-pressed={active}
                        disabled={locked}
                        onClick={() => resize(preset.w, preset.h)}
                        className={cn(
                          "flex h-[74px] flex-col items-center justify-center gap-1 rounded-xl border text-xs font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring/60 disabled:pointer-events-none disabled:opacity-50",
                          active ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:border-foreground/20 hover:bg-muted/50 hover:text-foreground",
                        )}
                      >
                        <ShapeIcon w={preset.w} h={preset.h} />
                        <span className="leading-none">{preset.name}</span>
                        <span className="font-mono text-[10px] leading-none opacity-70">
                          {preset.w}×{preset.h}
                        </span>
                      </button>
                    );
                  })}
                </div>
                <SliderField label="Width" disabled={locked} value={currentBox.w} min={MIN_W} max={GRID_COLS} format={(w) => `${w} of ${GRID_COLS} columns`} onChange={(w) => resize(w, currentBox.h)} />
                <SliderField label="Height" disabled={locked} value={currentBox.h} min={MIN_H} max={MAX_H} format={(h) => `${h} rows`} onChange={(h) => resize(currentBox.w, h)} />
              </Section>
              <Section
                title="Position"
                action={
                  <Button variant="outline" size="xs" disabled={locked || currentBox.y === 0} onClick={() => handlers.move({ ...currentBox, y: 0 })}>
                    <ArrowUpToLine />
                    Move to top
                  </Button>
                }
              >
                {currentBox.w >= GRID_COLS ? (
                  <p className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Move aria-hidden className="size-3.5" />
                    Full width, so it can only move up or down. Drag it on the dashboard.
                  </p>
                ) : (
                  <SliderField
                    label="Column"
                    disabled={locked}
                    value={currentBox.x + 1}
                    min={1}
                    max={GRID_COLS - currentBox.w + 1}
                    format={(x) => `${x} of ${GRID_COLS - currentBox.w + 1}`}
                    onChange={(x) => !locked && handlers.move({ ...currentBox, x: x - 1 })}
                  />
                )}
              </Section>
              <Section title="Spacing" description="Room between the edge and the content.">
                <SliderField label="Padding" value={draft.padding} min={4} max={28} format={(padding) => `${padding}px`} onChange={(padding) => set("padding", padding)} />
              </Section>
            </TabsContent>

            <TabsContent value="style" className={PANEL}>
              <Section title="Background">
                <BackgroundPicker value={draft.background} onChange={(background) => set("background", background)} themeLabel="The design's own theme" />
              </Section>
              <Section title="Shape">
                <SliderField label="Corner radius" value={draft.radius} min={0} max={32} format={(radius) => `${radius}px`} onChange={(radius) => set("radius", radius)} />
                <FieldRow label="Shadow">
                  <Segmented<WidgetShadow> label="Shadow" value={draft.shadow} options={SHADOW_OPTIONS} onChange={(shadow) => set("shadow", shadow)} />
                </FieldRow>
              </Section>
              <Section title="Border">
                <Segmented
                  label="Border width"
                  value={borderValue}
                  options={BORDER_OPTIONS.map(({ value, label }) => ({
                    value,
                    label,
                  }))}
                  onChange={(value) => set("borderWidth", BORDER_OPTIONS.find((option) => option.value === value)?.width ?? null)}
                />
                {draft.borderWidth !== 0 && (
                  <FieldRow label="Border color">
                    <ColorPicker label="Border color" value={draft.borderColor} presets={TEXT_PRESETS} autoLabel="Auto" onChange={(color) => set("borderColor", color)} />
                  </FieldRow>
                )}
              </Section>
            </TabsContent>

            <TabsContent value="text" className={PANEL}>
              <Section title="Text color" description={draft.textColor ? undefined : "Auto keeps text readable on the background you pick."}>
                <ColorPicker label="Text color" value={draft.textColor} presets={TEXT_PRESETS} autoLabel="Auto" onChange={(color) => set("textColor", color)} />
              </Section>
              <Section title="Typeface">
                <FieldRow label="Font">
                  <Segmented<FontFamily> label="Font" value={draft.fontFamily} options={FONT_OPTIONS} onChange={(family) => set("fontFamily", family)} />
                </FieldRow>
                <SliderField label="Text size" value={Math.round(draft.fontScale * 100)} min={80} max={140} step={5} format={(scale) => `${scale}%`} onChange={(scale) => set("fontScale", scale / 100)} />
              </Section>
              <Section title="Title style">
                <FieldRow label="Weight">
                  <Segmented<TitleWeight> label="Title weight" value={draft.titleWeight} options={WEIGHT_OPTIONS} onChange={(weight) => set("titleWeight", weight)} />
                </FieldRow>
                <div className="grid grid-cols-2 gap-2">
                  <ToggleChip label="Italic" pressed={draft.titleItalic} onChange={(on) => set("titleItalic", on)}>
                    <span className="font-serif italic">I</span> Italic
                  </ToggleChip>
                  <ToggleChip label="Uppercase" pressed={draft.titleUppercase} onChange={(on) => set("titleUppercase", on)}>
                    <span className="tracking-wider">AA</span> Uppercase
                  </ToggleChip>
                </div>
              </Section>
            </TabsContent>

            <TabsContent value="header" className={PANEL}>
              <Section title="Show in header">
                <div className="flex flex-col gap-2">
                  <SwitchRow icon={<Heading />} label="Title" checked={draft.showTitle} onChange={(on) => set("showTitle", on)} />
                  <SwitchRow icon={<ImageIcon />} label="Icon" description="The app logo, art or icon" checked={draft.showIcon} onChange={(on) => set("showIcon", on)} />
                  <SwitchRow icon={<Clock />} label="Last updated" description="Errors and updates in progress always show" checked={draft.showUpdated} onChange={(on) => set("showUpdated", on)} />
                </div>
              </Section>
              <Section title="Alignment">
                <Segmented<Alignment> label="Title alignment" value={draft.headerAlign} options={ALIGN_OPTIONS} onChange={(align) => set("headerAlign", align)} />
              </Section>
            </TabsContent>

            <TabsContent value="updates" className={PANEL}>
              <Section title="Data">
                <div className="flex flex-col gap-3 rounded-xl border bg-card/60 p-3">
                  <div className="flex items-center gap-3">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                      {current.refreshing ? <LoaderCircle aria-hidden className="size-4 animate-spin" /> : current.syncError ? <TriangleAlert aria-hidden className="size-4 text-destructive" /> : <Clock aria-hidden className="size-4" />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium">{current.refreshing ? "Updating now…" : current.syncError ? "Last update failed" : "Up to date"}</p>
                      <p className="line-clamp-2 text-xs text-muted-foreground" suppressHydrationWarning>
                        {current.syncError ?? `Data from ${formatDistanceToNowStrict(new Date(current.dataUpdatedAt), { addSuffix: true })}`}
                      </p>
                    </div>
                  </div>
                  {current.schedule && (
                    <Button variant="outline" size="sm" disabled={current.refreshing} onClick={handlers.refresh}>
                      <RefreshCw className={cn(current.refreshing && "animate-spin")} />
                      Update now
                    </Button>
                  )}
                </div>
              </Section>
              {current.schedule ? (
                <Section title="Automatic updates" description="How often this widget fetches new data.">
                  <SwitchRow
                    icon={<CalendarClock />}
                    label={current.scheduleEnabled ? ruleFrequency(current.schedule) : "Paused"}
                    description={`${describeRule(current.schedule)} (${current.timezone})`}
                    checked={current.scheduleEnabled}
                    onChange={(on) => !pausing && void pauseUpdates(on)}
                  />
                  <Button variant="outline" size="sm" onClick={() => setScheduling(true)}>
                    <CalendarClock />
                    Change schedule
                  </Button>
                </Section>
              ) : (
                <p className="rounded-xl border border-dashed px-3 py-4 text-center text-xs text-muted-foreground">This widget is a snapshot, so it has no update schedule.</p>
              )}
            </TabsContent>
          </div>
        </Tabs>

        <div className="flex items-center gap-2 border-t bg-muted/30 px-5 py-3">
          <p className={cn("flex min-w-0 flex-1 items-center gap-1.5 text-xs", error ? "text-destructive" : "text-muted-foreground")}>
            {!error && dirty && <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-amber-500" />}
            <span className="truncate">{error ?? (dirty ? "Unsaved style changes" : "No style changes")}</span>
          </p>
          <Button variant="ghost" size="sm" onClick={close}>
            {dirty ? "Discard" : "Close"}
          </Button>
          <Button size="sm" disabled={!dirty || saving} onClick={save}>
            {saving && <LoaderCircle className="animate-spin" />}
            Save
          </Button>
        </div>
        {/* Inside the popup, so it opens as a dialog nested in this one. */}
        {current.schedule && (
          <WidgetScheduleDialog
            open={scheduling}
            onOpenChange={setScheduling}
            widget={{
              id: current.id,
              title: current.title,
              rule: current.schedule,
              timezone: current.timezone,
              enabled: current.scheduleEnabled,
            }}
          />
        )}
      </SheetContent>
    </Sheet>
  );
}
