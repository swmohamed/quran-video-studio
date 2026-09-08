import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { SurahMeta } from "../../types";

export function normalizeSurahQuery(value: string): string {
  return value.normalize("NFKD").replace(/[\u0660-\u0669\u06f0-\u06f9]/g, (digit) => String(digit.charCodeAt(0) % 16))
    .replace(/\p{M}|ـ/gu, "").replace(/[أإآٱ]/g, "ا").replace(/ى/g, "ي")
    .toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
}

export function filterSurahs(surahs: SurahMeta[], query: string): SurahMeta[] {
  const term = normalizeSurahQuery(query);
  if (!term) return surahs;
  return surahs.filter((s) => /^\d+$/.test(term) ? s.number === Number(term) :
    [s.arabicName, s.englishName, s.englishNameTranslation].some((name) => normalizeSurahQuery(name).includes(term)));
}

export function SurahSelector({ surahs, value, onChange }: { surahs: SurahMeta[]; value: number; onChange: (number: number) => void }) {
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const selected = surahs.find((s) => s.number === value);
  const results = useMemo(() => filterSurahs(surahs, query), [surahs, query]);
  const choose = (surah: SurahMeta) => { if (surah.number !== value) onChange(surah.number); setOpen(false); setQuery(""); input.current?.focus(); };
  useEffect(() => {
    if (open) document.getElementById(`${id}-option-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active, open, id]);
  return <div ref={root} className="relative" onBlur={(event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) { setOpen(false); setQuery(""); }
  }}>
    <label htmlFor={`${id}-input`} className="mb-1.5 block text-[12px] font-medium text-ink-2">Surah</label>
    <div className="relative">
      <input ref={input} id={`${id}-input`} role="combobox" aria-autocomplete="list" aria-expanded={open}
        aria-controls={`${id}-list`} aria-activedescendant={open && results[active] ? `${id}-option-${active}` : undefined}
        autoComplete="off" dir="auto" className="qvs-input pe-9" placeholder="Search Arabic, English or number"
        value={open ? query : selected ? `${selected.number}. ${selected.englishName}` : ""}
        onFocus={() => { setOpen(true); setActive(Math.max(0, surahs.findIndex((s) => s.number === value))); }}
        onClick={() => { if (!open) { setOpen(true); setActive(Math.max(0, surahs.findIndex((s) => s.number === value))); } }}
        onChange={(event) => { setQuery(event.target.value); setActive(0); setOpen(true); }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Escape") { event.preventDefault(); setOpen(false); setQuery(""); }
          else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault(); setOpen(true);
            setActive((n) => Math.max(0, Math.min(results.length - 1, n + (event.key === "ArrowDown" ? 1 : -1))));
          } else if (event.key === "Enter" && open) { event.preventDefault(); if (results[active]) choose(results[active]); }
        }} />
      <span aria-hidden="true" className="pointer-events-none absolute end-3 top-2.5 text-ink-3">⌕</span>
    </div>
    {selected ? <div className={`mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 ${open ? "invisible" : ""}`}>
      <span lang="ar" dir="rtl" className="font-amiri text-xl leading-relaxed text-ink">{selected.arabicName}</span>
      <span className="text-[12px] text-ink-3">{selected.englishNameTranslation} · {selected.ayahCount} ayahs · {selected.revelationType}</span>
    </div> : null}
    {open ? <div className="absolute inset-x-0 top-[3.9rem] max-lg:top-[4.4rem] z-30 overflow-hidden rounded-md border border-line-strong bg-surface shadow-stage">
      <p className="border-b border-line px-3 py-2 text-[11px] text-ink-3" role="status">{results.length ? `${results.length} ${results.length === 1 ? "Surah" : "surahs"} · Arabic, English or number` : "No matching Surah. Try الفجر, Al-Fajr or 89."}</p>
      <ul id={`${id}-list`} role="listbox" aria-label="Surahs" className="max-h-[min(320px,40dvh)] overflow-y-auto scroll-thin">
        {results.map((s, index) => <li key={s.number} id={`${id}-option-${index}`} role="option" aria-selected={s.number === value}
          onMouseDown={(event) => event.preventDefault()} onClick={() => choose(s)}
          className={`flex min-h-14 cursor-pointer items-center gap-3 border-b border-line/50 px-3 py-2 ${index === active ? "bg-line text-ink" : "hover:bg-surface-2"}`}>
          <span className="w-7 shrink-0 text-[12px] tabular-nums text-gold">{s.number}</span>
          <span className="min-w-0 flex-1"><span className="block text-[13px] font-medium">{s.englishName}</span><span className="block truncate text-[11px] text-ink-3">{s.englishNameTranslation}</span></span>
          <span lang="ar" dir="rtl" className="shrink-0 font-amiri text-xl leading-relaxed">{s.arabicName}</span>
        </li>)}
      </ul>
    </div> : null}
  </div>;
}
