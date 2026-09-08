import { useEffect, useId, useState, type ReactNode } from "react";

export function Field({
  label,
  hint,
  children,
  htmlFor,
}: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
  htmlFor?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-[12px] font-medium tracking-wide text-ink-2">
        {label}
      </label>
      {children}
      {hint ? <p className="text-[12px] leading-snug text-ink-3">{hint}</p> : null}
    </div>
  );
}
export function Select({
  id,
  value,
  onChange,
  children,
  disabled,
  ariaLabel,
}: {
  id?: string;
  value: string;
  onChange: (v: string) => void;
  children: ReactNode;
  disabled?: boolean;
  ariaLabel?: string;
}) {
  return (
    <select
      id={id}
      aria-label={ariaLabel}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      className="qvs-input"
    >
      {children}
    </select>
  );
}

export function SliderRow({
  label,
  value,
  min,
  max,
  step = 1,
  unit = "",
  onChange,
  onReset,
  hint,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  onChange: (v: number) => void;
  onReset?: () => void;
  hint?: string;
}) {
  const id = useId();
  const formatted = String(Number(value.toFixed(4)));
  const [draft, setDraft] = useState(formatted);
  useEffect(() => setDraft(formatted), [formatted]);
  const commit = () => {
    const number = Number(draft);
    if (!draft.trim() || !Number.isFinite(number)) { setDraft(formatted); return; }
    const next = Math.max(min, Math.min(max, Number((min + Math.round((number - min) / step) * step).toFixed(4))));
    setDraft(String(next));
    if (next !== value) onChange(next);
  };
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between">
        <label htmlFor={id} className="text-[12px] font-medium tracking-wide text-ink-2">
          {label}
        </label>
        <span className="flex items-center gap-2">
          <input type="number" inputMode="decimal" aria-label={`${label} value`} value={draft} min={min} max={max} step={step}
            className="qvs-number-input" onChange={(event) => setDraft(event.target.value)} onBlur={commit}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.currentTarget.blur();
              else if (event.key === "Escape") { event.preventDefault(); setDraft(formatted); }
            }} />
          {unit ? <span className="w-4 text-[11px] text-ink-3">{unit}</span> : null}
          {onReset ? (
            <button
              type="button"
              onClick={onReset}
              aria-label={`Reset ${label}`}
              className="text-[11px] text-ink-3 underline-offset-2 hover:text-gold hover:underline"
            >
              reset
            </button>
          ) : null}
        </span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="qvs-range w-full cursor-pointer"
      />
      {hint ? <p className="text-[12px] leading-snug text-ink-3">{hint}</p> : null}
    </div>
  );
}

export function Toggle({
  label,
  checked,
  onChange,
  description,
  disabled,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  description?: string;
  disabled?: boolean;
}) {
  return (
    <label className={`flex min-h-11 items-center justify-between gap-3 py-1 ${disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer"}`}>
      <span className="flex flex-col">
        <span className="text-[13px] text-ink">{label}</span>
        {description ? <span className="text-[12px] text-ink-3">{description}</span> : null}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative h-6 w-10 shrink-0 rounded-full border transition-colors ${
          checked ? "border-gold bg-gold/90" : "border-line-strong bg-surface-2"
        }`}
      >
        <span
          className={`absolute top-0.5 h-4 w-4 rounded-full bg-canvas transition-[inset-inline-start] ${
            checked ? "start-[18px] bg-gold-ink" : "start-0.5 bg-ink-3"
          }`}
        />
      </button>
    </label>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  ariaLabel: string;
}) {
  return (
    <div role="radiogroup" aria-label={ariaLabel} className="qvs-seg">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(o.value)}
            onKeyDown={(event) => {
              const current = options.findIndex((option) => option.value === o.value);
              let next = current;
              if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (current + 1) % options.length;
              else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (current - 1 + options.length) % options.length;
              else if (event.key === "Home") next = 0;
              else if (event.key === "End") next = options.length - 1;
              else return;
              event.preventDefault();
              onChange(options[next].value);
              event.currentTarget.parentElement
                ?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[next]
                ?.focus();
            }}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function ColorRow({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className="flex min-h-10 items-center justify-between gap-3 py-0.5">
      <span className="text-[12px] font-medium text-ink-2">{label}</span>
      <span className="flex items-center gap-2">
        <span className="font-mono text-[11px] text-ink-3">{value}</span>
        <input
          type="color"
          aria-label={`${label} color`}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="h-8 w-9 cursor-pointer rounded-xs border border-line bg-transparent p-0.5"
        />
      </span>
    </div>
  );
}

export function Divider({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 py-1" aria-hidden="true">
      <span className="h-px flex-1 bg-line" />
      {label ? <span className="qvs-kicker">{label}</span> : null}
      <span className="h-px flex-1 bg-line" />
    </div>
  );
}
