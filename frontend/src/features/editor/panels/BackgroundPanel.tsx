import { MediaPreview } from "../MediaPreview";
import { useEffect, useRef, useState } from "react";
import type { BackgroundEntry, BackgroundSettings, StockItem } from "../../../types";
import { BackgroundStyleSet } from "../BackgroundStyleSet";
import { Segmented, SliderRow } from "../../../components/ui";
import { api } from "../../../lib/api";
import { platformPreset, searchOrientation } from "../../../lib/formats";
import { fmtDuration } from "../../../lib/time";
import { ensureClips, makeAyahClips, makeClip } from "../../../lib/bgTimeline";
import { isGoodMatch, itemOrientation, rankStockItems } from "../../../lib/stockRank";

const DEFAULTS = { brightness: 80, contrast: 100, saturation: 90, blur: 0, darkOverlay: 30 };

type LibraryTab = "recommended" | "library" | "upload" | "online";

const QUICK_QUERIES = [
  "ocean", "waves", "sunset", "sunrise", "clouds", "night sky", "stars", "moon",
  "mountains", "fog", "forest", "rain", "waterfall", "desert", "lake",
  "coast", "aerial", "nature", "space", "earth", "mosque", "islamic architecture",
];

function orientLabel(o: string | null | undefined): string {
  if (o === "portrait") return "Vertical";
  if (o === "landscape") return "Landscape";
  if (o === "square") return "Square";
  return "";
}

export function BackgroundPanel({
  backgrounds,
  settings,
  onChange,
  onUpload,
  onDownload,
  platform,
  resolution,
  audioDuration,
}: {
  backgrounds: BackgroundEntry[];
  settings: BackgroundSettings;
  onChange: (patch: Partial<BackgroundSettings>) => void;
  onUpload: (file: File) => Promise<void>;
  onDownload: (item: StockItem) => Promise<BackgroundEntry>;
  platform: string;
  resolution: "light" | "fhd" | "uhd";
  audioDuration: number | null;
}) {
  const [tab, setTab] = useState<LibraryTab>("recommended");
  const sourceRef = useRef<HTMLDivElement>(null);
  const currentRef = useRef({ settings, backgrounds });
  currentRef.current = { settings, backgrounds };
  useEffect(() => { if (sourceRef.current?.getClientRects().length) sourceRef.current.scrollIntoView({ block: "start" }); }, [tab]);
  const fileRef = useRef<HTMLInputElement>(null);
  const [libraryQuery, setLibraryQuery] = useState("");
  const [libraryKind, setLibraryKind] = useState<"all" | "video" | "image">("all");
  const [notice, setNotice] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [lastQuery, setLastQuery] = useState("");
  const [provider, setProvider] = useState<"pexels" | "pixabay">("pexels");
  const [mediaKind, setMediaKind] = useState<"image" | "video">("image");
  const [results, setResults] = useState<StockItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [downloadId, setDownloadId] = useState<string | null>(null);
  const [providers, setProviders] = useState<{ pexels: boolean; pixabay: boolean }>({ pexels: false, pixabay: false });
  const inputRef = useRef<HTMLInputElement>(null);
  const resultsRef = useRef<HTMLUListElement>(null);
  const scrollResultsRef = useRef(false);
  const searchControllerRef = useRef<AbortController | null>(null);
  const searchSequenceRef = useRef(0);
  const targetOrient = searchOrientation(platform);


  useEffect(() => {
    api.stockStatus().then((s) => {
      setProviders(s.providers);
      setProvider((current) => current === "pexels" && !s.providers.pexels && s.providers.pixabay
        ? "pixabay"
        : current);
    }).catch(() => undefined);
  }, []);

  useEffect(() => {
    return () => searchControllerRef.current?.abort();
  }, []);

  useEffect(() => {
    setResults((prev) => (prev.length ? rankStockItems(prev, audioDuration, targetOrient) : prev));
  }, [audioDuration, targetOrient]);

  useEffect(() => {
    if (!scrollResultsRef.current || !results.length) return;
    scrollResultsRef.current = false;
    resultsRef.current?.scrollIntoView({ block: "nearest", behavior: "auto" });
  }, [results]);

  const builtin = backgrounds.filter((b) => !b.uploaded);
  const uploaded = backgrounds.filter((b) => b.uploaded);
  const libraryItems = [...builtin, ...uploaded].filter((entry) => (libraryKind === "all" || entry.kind === libraryKind) && `${entry.name} ${entry.id}`.toLowerCase().includes(libraryQuery.trim().toLowerCase()));
  const selected = backgrounds.find((b) => b.id === settings.id);
  const output = platformPreset(platform);
  const outputScale = resolution === "uhd" ? 2 : resolution === "light" ? 0.5 : 1;
  const enlargement = selected?.width && selected?.height
    ? Math.max(output.width * outputScale / selected.width, output.height * outputScale / selected.height)
    : null;

  const pick = (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setUploadError(null);
    onUpload(file)
      .catch((e: Error) => setUploadError(e.message))
      .finally(() => setUploading(false));
  };

  const runSearch = async (q: string) => {
    const term = q.trim();
    if (!term) return;
    searchControllerRef.current?.abort();
    const controller = new AbortController();
    searchControllerRef.current = controller;
    const sequence = ++searchSequenceRef.current;
    setSearching(true);
    setSearchError(null);
    setResults([]);
    setLastQuery(term);
    try {
      const d = await api.stockSearch(term, provider, targetOrient, mediaKind, audioDuration, resolution, controller.signal);
      if (sequence !== searchSequenceRef.current) return;
      const ranked = rankStockItems(d.items, audioDuration, targetOrient);
      scrollResultsRef.current = true;
      setResults(ranked);
      if (!ranked.length) setSearchError("No results — try another keyword.");
    } catch (e) {
      if (sequence !== searchSequenceRef.current || (e instanceof DOMException && e.name === "AbortError")) return;
      setSearchError(e instanceof Error ? e.message : String(e));
    } finally {
      if (sequence === searchSequenceRef.current) setSearching(false);
    }
  };

  useEffect(() => {
    if (!lastQuery) return;
    void runSearch(lastQuery);
    // Refresh provider/format results; duration re-ranks locally without a refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [platform, provider, mediaKind, resolution]);

  const downloadAndUse = async (item: StockItem, usedSeconds?: number) => {
    const key = `${item.provider}:${item.id}`;
    setDownloadId(key);
    setSearchError(null);
    try {
      const entry = await onDownload(item);
      onChange({
        id: entry.id,
        clips: [...ensureClips(currentRef.current.settings, currentRef.current.backgrounds), makeClip(entry, usedSeconds)],
      });
      setNotice(`Added ${entry.name} to your timeline.`);
      setTab("library");
    } catch (e) {
      setSearchError(e instanceof Error ? e.message : String(e));
      throw e;
    } finally {
      setDownloadId(null);
    }
  };

  return (
    <div ref={sourceRef} className="flex flex-col gap-5">
      <div role="tablist" aria-label="Background source" className="qvs-seg qvs-source-nav">
        {([
          ["recommended", "Recommended"],
          ["library", "Library"],
          ["online", "Browse"],
          ["upload", "Upload"],
        ] as [LibraryTab, string][]).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            aria-controls={`background-source-${id}`}
            tabIndex={tab === id ? 0 : -1}
            id={`background-source-tab-${id}`}
            onKeyDown={(e) => {
              const ids: LibraryTab[] = ["recommended", "library", "online", "upload"];
              const at = ids.indexOf(id);
              let next = at;
              if (e.key === "ArrowRight") next = (at + 1) % ids.length;
              else if (e.key === "ArrowLeft") next = (at - 1 + ids.length) % ids.length;
              else if (e.key === "Home") next = 0;
              else if (e.key === "End") next = ids.length - 1;
              else return;
              e.preventDefault();
              setTab(ids[next]);
              requestAnimationFrame(() => document.getElementById(`background-source-tab-${ids[next]}`)?.focus());
            }}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      <details className="qvs-disclosure border-b border-line pb-2"><summary>Background adjustments</summary><div className="mt-4 flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <span className="qvs-kicker">Adjustments</span>
          <button
            type="button"
            onClick={() => onChange({ ...DEFAULTS })}
            className="text-[12px] text-ink-3 underline-offset-2 hover:text-gold hover:underline"
          >
            Reset all
          </button>
        </div>
          {selected?.width && selected?.height ? <p className="text-[12px] leading-relaxed text-ink-2">
            Source: {selected.width} × {selected.height}.
            {enlargement && enlargement > 1.05 ? ` This crop enlarges the source ${enlargement.toFixed(1)}×. A higher-resolution or matching-orientation source will retain more detail.` : " Enough source pixels for this export."}
          </p> : null}
        <SliderRow label="Brightness" unit="%" value={settings.brightness} min={20} max={150}
          onChange={(v) => onChange({ brightness: v })} />
        <SliderRow label="Contrast" unit="%" value={settings.contrast} min={20} max={200}
          onChange={(v) => onChange({ contrast: v })} />
        <SliderRow label="Saturation" unit="%" value={settings.saturation} min={0} max={200}
          onChange={(v) => onChange({ saturation: v })} />
        <SliderRow label="Blur" unit="px" value={settings.blur} min={0} max={40}
          onChange={(v) => onChange({ blur: v })} />
        <SliderRow label="Dark overlay" unit="%" value={settings.darkOverlay} min={0} max={90}
          onChange={(v) => onChange({ darkOverlay: v })} />
        <div className="flex flex-col gap-1.5">
          <span className="text-[12px] font-medium text-ink-2">Position</span>
          <Segmented
            ariaLabel="Background position"
            value={settings.position}
            onChange={(v) => onChange({ position: v })}
            options={[
              { value: "top", label: "Top" },
              { value: "center", label: "Center" },
              { value: "bottom", label: "Bottom" },
            ]}
          />
        </div>
      </div></details>
      {notice ? <p role="status" className="text-[12px] text-ok">{notice}</p> : null}
      <div id="background-source-recommended" role="tabpanel" aria-labelledby="background-source-tab-recommended" hidden={tab !== "recommended"}>
      <BackgroundStyleSet
        platform={platform}
        audioDuration={audioDuration}
        onManualSearch={(q) => {
          setQuery(q);
          setLastQuery(q.trim());
          setMediaKind("video");
          setTab("online");
          if (mediaKind === "video") void runSearch(q);
        }}
        onAdd={async (item, usedSeconds) => { await downloadAndUse(item, usedSeconds); }}
        onAddAll={async (pairs) => {
          setSearchError(null);
          try {
            const downloaded: { entry: BackgroundEntry; seconds: number }[] = [];
            const share = audioDuration && pairs.length ? audioDuration / pairs.length : 0;
            for (const pair of pairs) {
              const entry = await onDownload(pair.item);
              downloaded.push({ entry, seconds: pair.duration ?? share });
            }
            if (!downloaded.length) return;
            const clips = makeAyahClips(downloaded, settings.crossfade, settings.transitionDuration);
            onChange({ id: clips[0]?.sourceId ?? settings.id, clips });
            setNotice(`Timeline updated with ${clips.length} clips.`);
      setTab("library");
          } catch (e) {
            setSearchError(e instanceof Error ? e.message : String(e));
            throw e;
          }
        }}
      />
      </div>
      {tab === "library" ? (
        <div id="background-source-library" role="tabpanel" aria-labelledby="background-source-tab-library" className="flex flex-col gap-2">
          <h3 className="text-[14px] font-semibold">Your backgrounds</h3><p className="mb-1 text-[12px] text-ink-3">Use background replaces the sequence. Add clip appends to your timeline.</p>
          <label className="sr-only" htmlFor="background-library-search">Search your backgrounds</label>
          <input id="background-library-search" type="search" className="qvs-input" value={libraryQuery} placeholder="Search your backgrounds" onChange={(event) => setLibraryQuery(event.target.value)} />
          <Segmented ariaLabel="Library media type" value={libraryKind} onChange={setLibraryKind} options={[{ value: "all", label: "All" }, { value: "video", label: "Videos" }, { value: "image", label: "Images" }]} />
          <p className="my-1 text-[11px] text-ink-3" role="status">{libraryItems.length} {libraryItems.length === 1 ? "background" : "backgrounds"}</p>
          {libraryItems.length === 0 ? (
            <p className="rounded-sm border border-dashed border-line px-3 py-6 text-center text-[13px] text-ink-3">
              {backgrounds.length ? "No backgrounds match. Try another name or media type." : "No backgrounds yet. Upload a file or find one in Browse."}
            </p>
          ) : (
            <ul className="grid grid-cols-2 gap-3" aria-label="Background library">
              {libraryItems.map((b) => {
                const active = b.id === settings.id;
                return <li key={b.id} className={`overflow-hidden rounded-md border ${active ? "border-gold" : "border-line"}`}>
                  <MediaPreview thumb={b.thumb} src={b.url} kind={b.kind} label={b.name} />
                  <div className="flex flex-col gap-2 p-2.5">
                    <h4 className="break-words text-[13px] font-medium leading-snug">{b.name}</h4>
                    <p className="text-[11px] text-ink-3">{b.kind === "video" ? `Video${b.duration ? ` · ${fmtDuration(b.duration)}` : ""}` : "Image"}{active ? " · Selected" : ""}</p>
                    <button type="button" aria-label={`Use ${b.name} as background`} aria-pressed={active}
                      className={`qvs-btn px-2 ${active ? "qvs-btn-primary" : "qvs-btn-ghost"}`}
                      onClick={() => onChange({ id: b.id, clips: [makeClip(b)] })}>Use background</button>
                    <button type="button" aria-label={`Add clip ${b.name} to timeline`} className="qvs-btn qvs-btn-ghost px-2"
                      onClick={() => onChange({ id: b.id, clips: [...ensureClips(settings, backgrounds), makeClip(b)] })}>+ Add clip</button>
                  </div>
                </li>;
              })}
            </ul>
          )}
          {selected?.uploaded ? (
            <p className="text-[12px] text-ink-3">
              Uploaded background{selected.duration ? ` · ${fmtDuration(selected.duration)} source` : ""}
              {selected.kind === "video" ? " · loops if shorter than the recitation" : ""}
            </p>
          ) : null}
          {selected && !selected.uploaded && selected.id.startsWith("stock-") ? (
            <p className="text-[12px] text-ink-3">
              From the online library · saved permanently to your local backgrounds
            </p>
          ) : null}
        </div>
      ) : null}

      {tab === "upload" ? (
        <div id="background-source-upload" role="tabpanel" aria-labelledby="background-source-tab-upload" className="flex flex-col gap-3">
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="flex h-40 w-full flex-col items-center justify-center gap-2 rounded-sm border border-dashed border-line-strong text-ink-3 transition-colors hover:border-gold/70 hover:text-gold"
            aria-label="Upload background (MP4, WebM, JPG, PNG)"
            disabled={uploading}
          >
            <svg width="20" height="20" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path d="M8 11V3m0 0L5 6m3-3 3 3M3 13h10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <span className="text-[13px] font-medium">{uploading ? "Uploading…" : "Choose file"}</span>
            <span className="text-[12px]">MP4 · WebM · JPG · PNG · up to 200 MB</span>
          </button>
          <input
            ref={fileRef}
            type="file"
            accept="video/mp4,video/webm,image/jpeg,image/png"
            className="hidden"
            onChange={(e) => {
              pick(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          {uploadError ? (
            <p className="text-[13px] text-danger" role="alert">{uploadError}</p>
          ) : null}
        </div>
      ) : null}

      {tab === "online" ? (
        <div id="background-source-online" role="tabpanel" aria-labelledby="background-source-tab-online" className="flex flex-col gap-3">
          <p className="text-[12px] leading-relaxed text-ink-3">
            Search free stock media (Pexels &amp; Pixabay). Download &amp; add to timeline saves it to your library and the background track.
            {audioDuration && mediaKind === "video" ? (
              <span className="mt-1 block">
                Sorted for {fmtDuration(audioDuration)} of recitation — clips at or above that length first.
              </span>
            ) : (
              <span className="mt-1 block">
                Preferring {orientLabel(targetOrient).toLowerCase()} frames for {searchOrientation(platform) === "landscape" ? "16:9" : searchOrientation(platform) === "square" ? "1:1" : "9:16"} export.
              </span>
            )}
            {!providers.pexels && !providers.pixabay ? (
              <span className="mt-1 block text-danger">
                API keys not configured — add them to <code>data/stock_keys.json</code> or set
                PEXELS_API_KEY / PIXABAY_API_KEY, then restart the backend.
              </span>
            ) : null}
          </p>
          <form
            className="flex gap-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              runSearch(query);
            }}
          >
            <input
              ref={inputRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search ${mediaKind === "image" ? "photos" : "videos"}…`}
              aria-label="Search online backgrounds"
              className="qvs-input flex-1"
            />
            <button
              type="submit"
              disabled={searching || !query.trim()}
              className="qvs-btn qvs-btn-primary shrink-0 px-3.5"
            >
              {searching ? "Searching…" : "Search"}
            </button>
          </form>
          <div className="flex flex-col gap-2">
            <Segmented
              ariaLabel="Stock provider"
              value={provider}
              onChange={(v) => setProvider(v as "pexels" | "pixabay")}
              options={[
                { value: "pexels", label: "Pexels" },
                { value: "pixabay", label: "Pixabay" },
              ]}
            />
            <Segmented
              ariaLabel="Media type"
              value={mediaKind}
              onChange={(v) => setMediaKind(v as "image" | "video")}
              options={[
                { value: "image", label: "Photos" },
                { value: "video", label: "Videos" },
              ]}
            />
          </div>
          {results.length ? null : (
            <div className="flex flex-wrap gap-1.5" aria-label="Quick searches">
              {QUICK_QUERIES.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => {
                    setQuery(q);
                    runSearch(q);
                  }}
                  className="min-h-8 rounded-xs border border-line bg-surface-2 px-2 py-1 text-[12px] text-ink-2 transition-colors hover:border-gold/60 hover:text-ink"
                >
                  {q}
                </button>
              ))}
            </div>
          )}
          {searching ? (
            <p className="text-[12px] text-ink-3" aria-live="polite">Searching…</p>
          ) : null}
          {searchError ? (
            <div className="flex items-center justify-between gap-3" role="alert">
              <p className="text-[13px] text-danger">{searchError}</p>
              {lastQuery ? (
                <button
                  type="button"
                  onClick={() => void runSearch(lastQuery)}
                  disabled={searching}
                  className="qvs-btn h-8 shrink-0 px-3 text-[12px]"
                >
                  Retry
                </button>
              ) : null}
            </div>
          ) : null}

          {results.length ? (
            <ul ref={resultsRef} className="grid grid-cols-2 gap-2" aria-label="Search results">
              {results.map((item) => {
                const key = `${item.provider}:${item.id}`;
                const busy = downloadId === key;
                const orient = itemOrientation(item);
                const good = isGoodMatch(item, audioDuration, targetOrient);
                const title = item.author ? item.author : item.name;
                return (
                  <li key={key} className="overflow-hidden rounded-sm border border-line bg-surface-2">
                    <MediaPreview thumb={item.thumb} src={item.url} kind={item.kind} label={title} />
                    <div className="flex flex-col gap-1.5 px-2 py-2">
                      <div className="flex items-baseline justify-between gap-1">
                        <span className="truncate text-[12px] text-ink">{title}</span>
                        {good ? (
                          <span className="shrink-0 text-[10px] font-medium tracking-wide text-gold">Good Match</span>
                        ) : null}
                      </div>
                      <span className="truncate text-[11px] text-ink-3">
                        {item.provider}
                        {item.duration ? ` · ${fmtDuration(item.duration)}` : ""}
                        {orient ? ` · ${orientLabel(orient)}` : ""}
                        {item.width && item.height ? ` · ${item.width}×${item.height}` : ""}
                      </span>
                      <button
                        type="button"
                        disabled={downloadId !== null}
                        onClick={() => { void downloadAndUse(item).catch(() => undefined); }}
                        aria-label={
                          item.kind === "video" && item.duration
                            ? `Download and add ${title} to the timeline, ${fmtDuration(item.duration)}`
                            : `Download and add ${title} to the timeline`
                        }
                        className="qvs-btn qvs-btn-primary h-8 text-[12px]"
                      >
                        {busy ? "Downloading…" : "Add to timeline"}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>
      ) : null}


    </div>
  );
}
