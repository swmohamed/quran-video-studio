import { SurahSelector } from "../SurahSelector";
import type { AudioDuration, Reciter, SurahMeta, TranslationMeta } from "../../../types";
import { fmtDuration } from "../../../lib/time";

export function ContentPanel({
  surahs,
  surah,
  onSurah,
  fromAyah,
  toAyah,
  onFrom,
  onTo,
  ayahCount,
  reciters,
  reciter,
  onReciter,
  translations,
  translation,
  onTranslation,
  audioDuration,
}: {
  surahs: SurahMeta[];
  surah: number;
  onSurah: (n: number) => void;
  fromAyah: number;
  toAyah: number;
  onFrom: (n: number) => void;
  onTo: (n: number) => void;
  ayahCount: number;
  reciters: Reciter[];
  reciter: string;
  onReciter: (id: string) => void;
  translations: TranslationMeta[];
  translation: string;
  onTranslation: (id: string) => void;
  audioDuration?: AudioDuration | null;
}) {
  const selectedCount = toAyah - fromAyah + 1;
  const tooMany = selectedCount > 30;
  const activeTranslation = translations.find((t) => t.id === translation);
  const optionCount = Math.max(ayahCount, fromAyah, toAyah, 1);
  const ayahOptions = Array.from({ length: optionCount }, (_, i) => i + 1);
  const person =
    reciters.find((r) => r.versions?.some((v) => v.id === reciter)) ??
    reciters.find((r) => r.id === reciter);
  const versions = person?.versions ?? [];
  const activeVersion = versions.find((v) => v.id === reciter) ?? versions[0];

  return (
    <div className="flex flex-col gap-5">
      <SurahSelector surahs={surahs} value={surah} onChange={onSurah} />

      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1 text-[12px] font-medium tracking-wide text-ink-2">Ayah range</legend>
        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="from-ayah">From ayah</label>
          <select
            id="from-ayah"
            value={fromAyah}
            onChange={(e) => onFrom(Number(e.target.value))}
            className="qvs-input tabular-nums"
          >
            {ayahOptions.map((n) => (
              <option key={n} value={n}>From {n}</option>
            ))}
          </select>
          <span aria-hidden="true" className="text-ink-3">→</span>
          <label className="sr-only" htmlFor="to-ayah">To ayah</label>
          <select
            id="to-ayah"
            value={toAyah}
            onChange={(e) => onTo(Number(e.target.value))}
            className="qvs-input tabular-nums"
          >
            {ayahOptions.map((n) => (
              <option key={n} value={n}>To {n}</option>
            ))}
          </select>
        </div>
        <p className={`text-[12px] ${tooMany ? "text-danger" : "text-ink-3"}`} role={tooMany ? "alert" : undefined}>
          {selectedCount} {selectedCount === 1 ? "ayah" : "ayahs"} selected
          {tooMany ? " — maximum is 30 per video" : ""}
          {audioDuration && !tooMany
            ? ` · ${fmtDuration(audioDuration.duration)}${audioDuration.estimated ? " estimated" : ""}`
            : ""}
        </p>
      </fieldset>

      <div className="flex flex-col gap-1.5">
        <label htmlFor="reciter-select" className="text-[12px] font-medium tracking-wide text-ink-2">
          Reciter
        </label>
        <select
          id="reciter-select"
          value={person?.id ?? reciter}
          onChange={(e) => {
            const next = reciters.find((r) => r.id === e.target.value);
            onReciter(next?.defaultVersion ?? next?.versions?.[0]?.id ?? e.target.value);
          }}
          className="qvs-input"
        >
          {reciters.map((r) => (
            <option key={r.id} value={r.id}>
              {r.arabicName ? `${r.name} · ${r.arabicName}` : r.name}
            </option>
          ))}
        </select>
        {versions.length > 1 ? (
          <>
            <label htmlFor="reciter-version" className="mt-2 text-[12px] font-medium tracking-wide text-ink-2">
              Version
            </label>
            <select
              id="reciter-version"
              value={activeVersion?.id ?? reciter}
              onChange={(e) => onReciter(e.target.value)}
              className="qvs-input"
            >
              {versions.map((v) => (
                <option key={v.id} value={v.id}>{v.label}</option>
              ))}
            </select>
          </>
        ) : null}
        <p className="text-[12px] text-ink-3">
          {activeVersion?.mode === "verses"
            ? "Verse-by-verse audio for this recording; no matching full-surah timestamps."
            : versions.length > 1
              ? `${activeVersion?.label ?? "This version"} uses continuous full-surah audio with timestamps from the same recording.`
              : "Continuous full-surah audio with official verse timestamps; verse-by-verse fallback otherwise."}
        </p>
      </div>

      <div className="flex flex-col gap-1.5">
        <label htmlFor="translation-select" className="text-[12px] font-medium tracking-wide text-ink-2">
          Translation
        </label>
        <select
          id="translation-select"
          value={translation}
          onChange={(e) => onTranslation(e.target.value)}
          className="qvs-input"
        >
          {translations.map((t) => (
            <option key={t.id} value={t.id}>{t.name}</option>
          ))}
        </select>
        {activeTranslation?.attribution ? (
          <p className="text-[12px] leading-snug text-ink-3">{activeTranslation.attribution}</p>
        ) : null}
      </div>
    </div>
  );
}
