"use client";

import { useEffect, useState } from "react";
import { Grid3x3, LayoutDashboard, LoaderCircle, Rows3, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { BackgroundPicker, Section, Segmented, SwitchRow } from "@/components/widgets/customize/controls";
import { DEFAULT_DASHBOARD_APPEARANCE, type DashboardAppearance, type DashboardPattern } from "@/lib/widgets/appearance";

const PATTERN_OPTIONS: { value: DashboardPattern; label: string }[] = [
  { value: "none", label: "None" },
  { value: "dots", label: "Dots" },
  { value: "grid", label: "Grid" },
];

/**
 * The drawer for the dashboard's own look. Changes show live behind it as a draft, and only Save keeps them; closing
 * without saving puts the saved look back.
 */
export function DashboardCustomizeDrawer({
  open,
  saved,
  onPreview,
  onSave,
  onClose,
}: {
  open: boolean;
  saved: DashboardAppearance;
  onPreview: (appearance: DashboardAppearance | null) => void;
  onSave: (appearance: DashboardAppearance) => Promise<boolean>;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(saved);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (open) {
      setDraft(saved);
      setError(undefined);
    }
    // Only when it opens: a save while open shouldn't reset what's being edited.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (open) onPreview(draft);
  }, [open, draft, onPreview]);

  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const isDefault = JSON.stringify(draft) === JSON.stringify(DEFAULT_DASHBOARD_APPEARANCE);

  const close = () => {
    onPreview(null);
    onClose();
  };

  const save = async () => {
    setSaving(true);
    setError(undefined);
    const ok = await onSave(draft);
    setSaving(false);
    if (ok) close();
    else setError("Couldn't save these changes. Please try again.");
  };

  return (
    <Sheet open={open} onOpenChange={(next) => !next && close()} disablePointerDismissal={dirty}>
      <SheetContent side="right" overlayClassName="bg-transparent supports-backdrop-filter:backdrop-blur-none" className="w-full gap-0 p-0 data-[side=right]:sm:max-w-[400px]">
        <SheetHeader className="border-b px-5 pt-4 pb-3">
          <SheetTitle className="flex items-center gap-2 pr-8 text-base font-semibold">
            <LayoutDashboard aria-hidden className="size-4 text-primary" />
            Customize dashboard
          </SheetTitle>
          <SheetDescription className="text-xs">Background and how widgets arrange themselves.</SheetDescription>
        </SheetHeader>

        <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-5 py-5">
          <Section title="Background">
            <BackgroundPicker value={draft.background} onChange={(background) => setDraft((current) => ({ ...current, background }))} themeLabel="The app's standard background" />
          </Section>
          <Section title="Pattern" description="A subtle texture over the background.">
            <Segmented<DashboardPattern> label="Pattern" value={draft.pattern} options={PATTERN_OPTIONS} onChange={(pattern) => setDraft((current) => ({ ...current, pattern }))} />
          </Section>
          <Section title="Arrangement">
            <SwitchRow
              icon={draft.compact ? <Rows3 /> : <Grid3x3 />}
              label="Auto-arrange"
              description={draft.compact ? "Widgets float up to fill gaps" : "Widgets stay exactly where you drop them"}
              checked={draft.compact}
              onChange={(compact) => setDraft((current) => ({ ...current, compact }))}
            />
          </Section>
        </div>

        <div className="flex items-center gap-2 border-t bg-muted/30 px-5 py-3">
          <Button variant="ghost" size="sm" disabled={isDefault} onClick={() => setDraft(DEFAULT_DASHBOARD_APPEARANCE)} className="mr-auto">
            <RotateCcw />
            Reset
          </Button>
          {error && <p className="min-w-0 flex-1 text-xs text-destructive">{error}</p>}
          <Button variant="ghost" onClick={close}>
            {dirty ? "Discard" : "Close"}
          </Button>
          <Button disabled={!dirty || saving} onClick={save}>
            {saving && <LoaderCircle className="animate-spin" />}
            Save
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
}
