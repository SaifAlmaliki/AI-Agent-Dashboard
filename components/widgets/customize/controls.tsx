"use client";

import { useEffect, useId, useState, type ReactNode } from "react";
import { Check, ImageIcon, Paintbrush, Palette, SwatchBook } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { backgroundStyle, GRADIENT_PRESETS, imageLayerStyle, isImageUrl, SOLID_PRESETS, type Background, type BackgroundKind } from "@/lib/widgets/appearance";

/** A titled group of settings in a drawer. */
export function Section({ title, description, children, action }: { title: string; description?: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-[0.8rem] font-semibold tracking-tight text-foreground">{title}</h3>
          {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function FieldRow({ label, value, children, htmlFor }: { label: string; value?: ReactNode; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 text-xs">
        <label htmlFor={htmlFor} className="font-medium text-muted-foreground">
          {label}
        </label>
        {value !== undefined && <span className="font-mono text-[11px] text-foreground tabular-nums">{value}</span>}
      </div>
      {children}
    </div>
  );
}

export function SliderField({ label, value, min, max, step = 1, format, onChange, disabled }: { label: string; value: number; min: number; max: number; step?: number; format?: (value: number) => string; onChange: (value: number) => void; disabled?: boolean }) {
  return (
    <FieldRow label={label} value={format ? format(value) : value}>
      <Slider aria-label={label} disabled={disabled} min={min} max={max} step={step} value={[value]} onValueChange={(next) => onChange(Array.isArray(next) ? next[0] : next)} className={cn(disabled && "opacity-50")} />
    </FieldRow>
  );
}

/** A row of mutually exclusive choices, like a segmented control. */
export function Segmented<T extends string>({ label, value, options, onChange, className }: { label: string; value: T; options: { value: T; label: ReactNode; title?: string }[]; onChange: (value: T) => void; className?: string }) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("grid gap-1 rounded-lg bg-muted p-1", className)} style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={value === option.value}
          title={option.title}
          onClick={() => onChange(option.value)}
          className={cn(
            "flex h-7 min-w-0 items-center justify-center gap-1 rounded-md px-1.5 text-xs font-medium text-muted-foreground transition-all outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 [&_svg]:size-3.5",
            value === option.value && "bg-background text-foreground shadow-sm dark:bg-input/40",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function SwitchRow({ label, description, checked, onChange, icon }: { label: string; description?: string; checked: boolean; onChange: (checked: boolean) => void; icon?: ReactNode }) {
  const id = useId();
  return (
    <div className="flex items-center gap-3 rounded-xl border bg-card/60 px-3 py-2.5">
      {icon && <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground [&_svg]:size-4">{icon}</span>}
      <label htmlFor={id} className="min-w-0 flex-1 cursor-pointer">
        <span className="block text-sm font-medium">{label}</span>
        {description && <span className="block text-xs text-muted-foreground">{description}</span>}
      </label>
      <Switch id={id} checked={checked} onCheckedChange={(next) => onChange(next)} />
    </div>
  );
}

const HEX = /^#[0-9a-f]{6}$/i;

/** Swatches, the system color picker, and a hex box that only applies a whole, valid color. */
export function ColorPicker({ label, value, presets, onChange, autoLabel }: { label: string; value: string | null; presets: string[]; onChange: (value: string | null) => void; autoLabel?: string }) {
  const [text, setText] = useState(value ?? "");
  useEffect(() => setText(value ?? ""), [value]);
  const id = useId();

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {autoLabel && (
          <button
            type="button"
            onClick={() => onChange(null)}
            aria-pressed={value === null}
            className={cn("h-7 rounded-full border px-2.5 text-xs font-medium transition-colors", value === null ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground")}
          >
            {autoLabel}
          </button>
        )}
        {presets.map((color) => (
          <button
            key={color}
            type="button"
            title={color}
            aria-label={`${label} ${color}`}
            aria-pressed={value?.toLowerCase() === color}
            onClick={() => onChange(color)}
            className={cn("relative size-7 rounded-full border border-black/10 shadow-xs transition-transform outline-none hover:scale-110 focus-visible:ring-2 focus-visible:ring-ring dark:border-white/15", value?.toLowerCase() === color && "ring-2 ring-primary ring-offset-2 ring-offset-background")}
            style={{ background: color }}
          >
            {value?.toLowerCase() === color && <Check aria-hidden className="absolute inset-0 m-auto size-3.5 mix-blend-difference" color="#fff" />}
          </button>
        ))}
      </div>
      <div className="flex items-center gap-2">
        <label className="relative size-8 shrink-0 cursor-pointer overflow-hidden rounded-lg border shadow-xs" title="Pick any color" style={{ background: value ?? "transparent" }}>
          {!value && <Palette aria-hidden className="absolute inset-0 m-auto size-4 text-muted-foreground" />}
          <input type="color" aria-label={`${label}: pick any color`} value={value ?? "#2563eb"} onChange={(event) => onChange(event.target.value.toLowerCase())} className="absolute inset-0 cursor-pointer opacity-0" />
        </label>
        <Input
          id={id}
          aria-label={`${label} hex`}
          placeholder={autoLabel ? "Automatic" : "#000000"}
          value={text}
          spellCheck={false}
          maxLength={7}
          className="h-8 font-mono text-xs uppercase"
          onChange={(event) => {
            const next = event.target.value.startsWith("#") ? event.target.value : `#${event.target.value}`;
            setText(event.target.value);
            if (HEX.test(next)) onChange(next.toLowerCase());
          }}
          onBlur={() => setText(value ?? "")}
        />
      </div>
    </div>
  );
}

const KIND_OPTIONS: { value: BackgroundKind; label: ReactNode; title: string }[] = [
  { value: "theme", label: <SwatchBook aria-hidden />, title: "Default" },
  { value: "solid", label: <Paintbrush aria-hidden />, title: "Solid color" },
  { value: "gradient", label: <Palette aria-hidden />, title: "Gradient" },
  { value: "image", label: <ImageIcon aria-hidden />, title: "Image" },
];

/**
 * Picks a background of any kind. Switching kinds starts from a sensible value, and returning keeps what was there. An image
 * applies only once there's a valid link, so until then the previous background stays.
 */
export function BackgroundPicker({ value, onChange, themeLabel }: { value: Background; onChange: (value: Background) => void; themeLabel: string }) {
  // Remembers each kind's last settings, so flipping between kinds while exploring loses nothing.
  const [memory, setMemory] = useState<Partial<Record<BackgroundKind, Background>>>({ [value.kind]: value });
  useEffect(() => setMemory((current) => ({ ...current, [value.kind]: value })), [value]);
  const [shownKind, setShownKind] = useState<BackgroundKind>(value.kind);
  useEffect(() => setShownKind(value.kind), [value.kind]);
  const savedUrl = value.kind === "image" ? value.url : "";
  const [url, setUrl] = useState(savedUrl);
  useEffect(() => {
    if (savedUrl) setUrl(savedUrl);
  }, [savedUrl]);
  const urlValid = isImageUrl(url.trim());
  const image = value.kind === "image" ? value : null;

  const pick = (kind: BackgroundKind) => {
    setShownKind(kind);
    if (kind === value.kind) return;
    const remembered = memory[kind];
    if (remembered) return onChange(remembered);
    switch (kind) {
      case "theme":
        return onChange({ kind: "theme" });
      case "solid":
        return onChange({ kind: "solid", color: "#ffffff" });
      case "gradient": {
        const { from, to, angle } = GRADIENT_PRESETS[0];
        return onChange({ kind: "gradient", from, to, angle });
      }
      case "image":
        if (urlValid) onChange({ kind: "image", url: url.trim(), dim: 35 });
        return;
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <Segmented label="Background type" value={shownKind} options={KIND_OPTIONS} onChange={pick} />
      <p className="-mt-1 text-xs text-muted-foreground">{shownKind === "theme" ? themeLabel : KIND_OPTIONS.find((option) => option.value === shownKind)?.title}</p>

      {value.kind === "solid" && <ColorPicker label="Background" value={value.color} presets={SOLID_PRESETS} onChange={(color) => color && onChange({ ...value, color })} />}

      {value.kind === "gradient" && (
        <>
          <div className="grid grid-cols-5 gap-2">
            {GRADIENT_PRESETS.map((preset) => {
              const active = preset.from === value.from && preset.to === value.to;
              return (
                <button
                  key={preset.name}
                  type="button"
                  title={preset.name}
                  aria-label={`${preset.name} gradient`}
                  aria-pressed={active}
                  onClick={() => onChange({ kind: "gradient", from: preset.from, to: preset.to, angle: preset.angle })}
                  className={cn("aspect-square rounded-xl border border-black/5 shadow-xs transition-transform outline-none hover:scale-105 focus-visible:ring-2 focus-visible:ring-ring dark:border-white/10", active && "ring-2 ring-primary ring-offset-2 ring-offset-background")}
                  style={backgroundStyle({ kind: "gradient", from: preset.from, to: preset.to, angle: preset.angle })}
                />
              );
            })}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <FieldRow label="From">
              <ColorPicker label="Gradient start" value={value.from} presets={[]} onChange={(color) => color && onChange({ ...value, from: color })} />
            </FieldRow>
            <FieldRow label="To">
              <ColorPicker label="Gradient end" value={value.to} presets={[]} onChange={(color) => color && onChange({ ...value, to: color })} />
            </FieldRow>
          </div>
          <SliderField label="Angle" value={value.angle} min={0} max={360} step={5} format={(angle) => `${angle}°`} onChange={(angle) => onChange({ ...value, angle })} />
        </>
      )}

      {shownKind === "image" && (
        <>
          <div className="relative flex aspect-[16/7] items-center justify-center overflow-hidden rounded-xl border bg-muted text-xs text-muted-foreground">
            {image ? (
              <>
                <span aria-hidden className="absolute inset-0 bg-cover bg-center" style={imageLayerStyle(image.url)} />
                <span aria-hidden className="absolute inset-0 bg-black" style={{ opacity: image.dim / 100 }} />
              </>
            ) : (
              <span className="flex items-center gap-1.5">
                <ImageIcon aria-hidden className="size-4" />
                Paste an image link below
              </span>
            )}
          </div>
          <FieldRow label="Image link (https)">
            <Input
              value={url}
              inputMode="url"
              placeholder="https://example.com/photo.jpg"
              aria-invalid={url.length > 0 && !urlValid}
              onChange={(event) => {
                setUrl(event.target.value);
                const next = event.target.value.trim();
                if (isImageUrl(next)) onChange({ kind: "image", url: next, dim: image?.dim ?? 35 });
              }}
              className="text-xs"
            />
            {url.length > 0 && !urlValid && <p className="text-xs text-destructive">Use a full https:// link to an image.</p>}
          </FieldRow>
          {image && <SliderField label="Darken" value={image.dim} min={0} max={85} format={(dim) => `${dim}%`} onChange={(dim) => onChange({ ...image, dim })} />}
        </>
      )}
    </div>
  );
}
