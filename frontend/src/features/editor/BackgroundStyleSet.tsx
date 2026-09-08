import { MediaPreview } from "./MediaPreview";
import { useEffect, useRef, useState } from "react";
import type { BackgroundSetClip, BackgroundSetResult, BackgroundStyle, StockItem } from "../../types";
import { Segmented, Toggle } from "../../components/ui";
import { api } from "../../lib/api";

import { fmtDuration } from "../../lib/time";
import { AiVisualSettings } from "./AiVisualSettings";

function itemKey(item: StockItem): string {
  return `${item.provider}:${item.id}`;
}

function clipKey(clip: BackgroundSetClip): string {
  return clip.item ? itemKey(clip.item) : `clip-${clip.index}`;
}

type ChipItem = { id: string; label: string };

const NATURE_CATS: ChipItem[] = [
  { id: "ocean", label: "Ocean" },
  { id: "mountains", label: "Mountains" },
  { id: "forest", label: "Forest" },
  { id: "rain", label: "Rain" },
  { id: "desert", label: "Desert" },
  { id: "fog", label: "Fog" },
  { id: "lake", label: "Lake" },
  { id: "coast", label: "Coast" },
  { id: "clouds", label: "Clouds" },
  { id: "sunset", label: "Sunset" },
  { id: "sunrise", label: "Sunrise" },
];

const SYMBOLIC_CATS: ChipItem[] = [
  { id: "walking", label: "Walking" },
  { id: "silhouette", label: "Silhouette" },
  { id: "path", label: "Path / Road" },
  { id: "dark_cinematic", label: "Dark Cinematic" },
  { id: "moody_human", label: "Moody Human Scenes" },
  { id: "slow_movement", label: "Slow Movement" },
  { id: "reflection", label: "Reflection / Contemplation" },
  { id: "distant_people", label: "Distant People" },
  { id: "minimal", label: "Minimal Cinematic Scenes" },
];

const TRAIT_CHIPS: ChipItem[] = [
  { id: "calm_symbolic", label: "Calm Symbolic" },
  { id: "moody", label: "Moody Background" },
  { id: "clean_frame", label: "Clean Frame for Quran Text" },
  { id: "not_literal", label: "Not Literal" },
  { id: "not_distracting", label: "Not Distracting" },
];

const DEFAULT_TRAITS = ["clean_frame", "not_literal", "not_distracting"];

const STYLE_HINT: Record<BackgroundStyle, string> = {
  nature: "Land and water that share one mood. Pick the places you want in the set.",
  symbolic: "Symbolic / Cinematic — distant figures, paths, and quiet motion. Not a story scene.",
  mixed: "Nature and symbolic clips in one coherent set. Do not mix unrelated worlds.",
};

function defaultCategories(style: BackgroundStyle): string[] {
  if (style === "symbolic") return ["walking", "silhouette"];
  if (style === "mixed") return ["mountains", "fog", "silhouette"];
  return ["mountains"];
}

function allowedCategoryIds(style: BackgroundStyle): Set<string> {
  if (style === "nature") return new Set(NATURE_CATS.map((c) => c.id));
  if (style === "symbolic") return new Set(SYMBOLIC_CATS.map((c) => c.id));
  return new Set([...NATURE_CATS, ...SYMBOLIC_CATS].map((c) => c.id));
}

function ChipGroup({
  label,
  items,
  selected,
  onToggle,
}: {
  label: string;
  items: ChipItem[];
  selected: string[];
  onToggle: (id: string) => void;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="qvs-kicker">{label}</p>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label={label}>
        {items.map((item) => {
          const on = selected.includes(item.id);
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={on}
              onClick={() => onToggle(item.id)}
              className={`min-h-8 rounded-xs border px-2 py-1 text-[12px] transition-colors ${
                on
                  ? "border-gold/70 bg-gold/15 text-gold"
                  : "border-line bg-surface-2 text-ink-2 hover:border-gold/60 hover:text-ink"
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
export function BackgroundStyleSet({
  platform,
  audioDuration,
  onAdd,
  onAddAll,
  onManualSearch,
}: {
  platform: string;
  audioDuration: number | null;
  onAdd: (item: StockItem, usedSeconds?: number) => Promise<void>;
  onAddAll: (pairs: { item: StockItem; duration: number | null }[]) => Promise<void>;
  onManualSearch: (query: string) => void;
}) {
  const [style, setStyle] = useState<BackgroundStyle>("nature");
  const [categories, setCategories] = useState<string[]>(() => defaultCategories("nature"));
  const [traits, setTraits] = useState<string[]>(() => [...DEFAULT_TRAITS]);
  const [result, setResult] = useState<BackgroundSetResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hasKey, setHasKey] = useState(false);
  const [aiOn, setAiOn] = useState(false);
  const resultsRef = useRef<HTMLDivElement>(null);
  const requestId = useRef(0);
  const [rotate, setRotate] = useState(0);
  const useAi = aiOn && hasKey;
  const isTikTokVertical = platform === "tiktok";

  useEffect(() => {
    if (isTikTokVertical) {
      setTraits((current) => current.includes("calm_symbolic") ? current : ["calm_symbolic", ...current]);
    }
  }, [isTikTokVertical]);

  const changeStyle = (next: BackgroundStyle) => {
    setStyle(next);
    setCategories((prev) => {
      const keep = prev.filter((id) => allowedCategoryIds(next).has(id));
      return keep.length ? keep : defaultCategories(next);
    });
  };

  const toggleCategory = (id: string) => {
    setCategories((prev) => {
      if (prev.includes(id)) {
        const next = prev.filter((x) => x !== id);
        return next.length ? next : prev;
      }
      return [...prev, id];
    });
  };

  const toggleTrait = (id: string) => {
    setTraits((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  useEffect(() => {
    requestId.current++;
    setBusy(false);
    setResult(null);
    setError(null);
    setRotate(0);
  }, [style, categories.join("|"), traits.join("|"), platform, audioDuration]);

  const run = async (opts?: { exclude?: string[]; replaceIndex?: number; nextRotate?: number }) => {
    const request = ++requestId.current;
    setBusy(true);
    setError(null);
    const nextRotate = opts?.nextRotate ?? rotate;
    try {
      const next = await api.backgroundSet({
        style,
        platform,
        audioDuration,
        excludeIds: opts?.exclude ?? [],
        replaceIndex: opts?.replaceIndex,
        familyId: opts?.replaceIndex != null ? result?.family : undefined,
        rotate: nextRotate,
        useAi,
        categories,
        traits,
      });
      if (request !== requestId.current) return;
      if (opts?.replaceIndex != null && result) {
        const fresh = next.clips[0];
        if (!fresh?.item) {
          setError("No replacement video was found. Try Search again.");
          return;
        }
        const clips = result.clips.map((c) => (c.index === opts.replaceIndex ? { ...fresh, index: c.index } : c));
        setResult({
          ...result,
          note: next.note,
          clips,
          items: clips.map((c) => c.item).filter((x): x is StockItem => !!x),
          queries: clips.map((c) => c.query),
        });
        return;
      }
      setResult(next);
      requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ block: "start", behavior: "auto" }));
      setRotate(nextRotate);
      if (!next.clips.some((c) => c.item)) {
        setError("No matching videos were found. Check stock API keys, then search again.");
      }
    } catch (e) {
      if (request === requestId.current) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (request === requestId.current) setBusy(false);
    }
  };

  const clips = result?.clips ?? [];
  const addable = clips.filter((c) => c.item);
  const usedIds = addable.map((c) => itemKey(c.item!));

  return (
    <section className="flex flex-col gap-2.5 rounded-sm border border-line bg-surface-2/60 p-3">
      <div>
        <h3 className="text-[12px] font-medium tracking-wide text-ink-2">Background style</h3>
        <p className="mt-0.5 text-[12px] leading-snug text-ink-3">
          Find a coordinated set, preview each clip, then choose what to use.
        </p>
      </div>
      {isTikTokVertical ? (
        <p className="rounded-xs border border-gold/25 bg-gold/8 px-2.5 py-2 text-[12px] leading-snug text-ink-2">
          <b className="font-medium text-gold">TikTok-ready · خلفيات عمودية هادئة</b><br />
          Portrait clips, calm motion, and clear space around the verse are preferred. Keep text inside the Preview safe zones.
        </p>
      ) : null}
      <Segmented
        ariaLabel="Main style"
        value={style}
        onChange={changeStyle}
        options={[
          { value: "nature", label: "Nature" },
          { value: "symbolic", label: "Symbolic" },
          { value: "mixed", label: "Mixed" },
        ]}
      />
      <p className="text-[12px] leading-snug text-ink-3">{STYLE_HINT[style]}</p>

      {style === "mixed" ? (
        <>
          <ChipGroup label="Nature" items={NATURE_CATS} selected={categories} onToggle={toggleCategory} />
          <ChipGroup
            label="Symbolic / Cinematic"
            items={SYMBOLIC_CATS}
            selected={categories}
            onToggle={toggleCategory}
          />
        </>
      ) : (
        <ChipGroup
          label={style === "symbolic" ? "Symbolic / Cinematic" : "Categories"}
          items={style === "symbolic" ? SYMBOLIC_CATS : NATURE_CATS}
          selected={categories}
          onToggle={toggleCategory}
        />
      )}

      <details className="qvs-disclosure"><summary>Refine mood &amp; search</summary><div className="mt-3 flex flex-col gap-3">
      <ChipGroup label="Visual traits" items={TRAIT_CHIPS} selected={traits} onToggle={toggleTrait} />

      <Toggle
        label="AI query refine"
        checked={useAi}
        disabled={!hasKey}
        onChange={(v) => {
          if (v && !hasKey) return;
          setAiOn(v);
          api.saveAiSettings({ enabled: v }).catch(() => undefined);
        }}
        description={
          hasKey
            ? "On: the model only rewrites visual-style search words. It does not read the ayahs."
            : "Optional. Add an AI API key to refine style search words."
        }
      />
      <AiVisualSettings
        onStatus={(s) => {
          setHasKey(s.hasKey);
          setAiOn(s.hasKey && s.enabled);
        }}
      />
      </div></details>
      <div className="flex items-start justify-end gap-2">
        <button
          type="button"
          className="qvs-btn qvs-btn-primary shrink-0 px-3"
          disabled={busy || adding !== null}
          onClick={() => void run({
            exclude: usedIds,
            nextRotate: result ? rotate + 1 : rotate,
          })}
        >
          {busy ? "Finding…" : result ? "Search again" : "Find 3 videos"}
        </button>
      </div>
      {error ? <p className="text-[13px] text-danger" role="alert">{error}</p> : null}
      {busy ? <p role="status" className="flex items-center gap-2 py-3 text-[12px] text-ink-2"><span className="qvs-spinner" aria-hidden="true" />Finding matching videos…</p> : null}
      {result?.note ? <p className="text-[12px] leading-snug text-ink-3">{result.note}</p> : null}

      {clips.length ? (
        <>
          <div ref={resultsRef} className="scroll-mt-16 border-t border-line pt-3">
            <h3 className="text-[14px] font-semibold text-ink">Recommended set</h3>
            <p className="mb-3 mt-1 text-[12px] text-ink-3">Preview without changing your video. Add a clip or use the whole set.</p>
          </div>
          <ul className="flex flex-col gap-4" aria-label="Recommended videos">
            {clips.map((clip) => {
              const item = clip.item;
              const key = clipKey(clip);
              const working = adding === key;
              const used = clip.duration;
              return <li key={`${clip.index}-${key}`} className="overflow-hidden rounded-md border border-line bg-surface">
                <MediaPreview thumb={item?.thumb} src={item?.url} kind="video" label={`${clip.index + 1}. ${clip.theme}`} roomy />
                <div className="flex flex-col gap-2 p-3">
                  <div className="flex items-start justify-between gap-3">
                    <h4 className="text-[14px] font-medium">{clip.index + 1}. {clip.theme}</h4>
                    <span className="shrink-0 text-[12px] tabular-nums text-gold">{used != null ? `${fmtDuration(used)} in video` : ""}</span>
                  </div>
                  {item ? <p className="text-[12px] text-ink-3">{item.provider} · {item.author || item.name}{item.duration ? ` · ${fmtDuration(item.duration)} source` : ""}</p> : <p className="text-[12px] text-ink-3">No match yet. Try another clip or browse manually.</p>}
                  {clip.reason ? <p className="text-[12px] leading-relaxed text-ink-2">{clip.reason}</p> : null}
                  <div className="grid grid-cols-2 gap-2">
                    <button type="button" className="qvs-btn qvs-btn-primary px-3" disabled={!item || adding !== null || busy}
                      onClick={() => { if (!item) return; setAdding(key); void onAdd(item, used ?? undefined).catch((e) => setError(e instanceof Error ? e.message : String(e))).finally(() => setAdding(null)); }}>
                      {working ? "Adding…" : "Add to timeline"}
                    </button>
                    <button type="button" className="qvs-btn qvs-btn-ghost px-3" disabled={busy || adding !== null}
                      onClick={() => void run({ exclude: usedIds, replaceIndex: clip.index })}>Find another</button>
                  </div>
                  <button type="button" className="min-h-8 text-start text-[12px] text-ink-3 underline underline-offset-4 hover:text-gold" disabled={!clip.query} onClick={() => onManualSearch(clip.query)}>Browse “{clip.query || clip.theme}”</button>
                </div>
              </li>;
            })}
          </ul>
          <button
            type="button"
            className="qvs-btn qvs-btn-primary w-full"
            disabled={busy || adding !== null || addable.length < 1}
            onClick={() => {
              setAdding("all");
              void onAddAll(addable.map((c) => ({ item: c.item!, duration: c.duration }))).catch((e) => setError(e instanceof Error ? e.message : String(e))).finally(() => setAdding(null));
            }}
          >
            {adding === "all" ? "Adding…" : `Replace timeline with ${addable.length} clips`}
          </button>
        </>
      ) : null}
    </section>
  );
}
