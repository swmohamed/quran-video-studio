import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, SetStateAction } from "react";
import type {
  AudioDuration,
  Ayah,
  BackgroundEntry,
  EditorSettings,
  FontCatalog,
  HealthReport,
  JobSnapshot,
  Preset,
  Reciter,
  StockItem,
  SurahMeta,
  TranslationMeta,
} from "../../types";
import { api } from "../../lib/api";
import { applyPreset, loadSettings, saveSettings } from "../../lib/settings";
import { PLATFORM_ORDER, PLATFORM_PRESETS, platformPreset } from "../../lib/formats";
import { ayahIndexAtTime, ensureClips, makeClip, timeAtAyahIndex, timelineFromDuration } from "../../lib/bgTimeline";
import { prefetchQpcPages } from "../../lib/qpcFonts";
import { pollRenderJob, recalledRender, rememberRender } from "../../lib/renderPolling";
import { useSettingsHistory } from "../../lib/useSettingsHistory";
import { fmtDuration } from "../../lib/time";
import { LogoMark } from "../../components/Logo";
import { PreviewStage } from "./PreviewStage";
import { BackgroundTimeline } from "./BackgroundTimeline";
import { ContentPanel } from "./panels/ContentPanel";
import { BackgroundPanel } from "./panels/BackgroundPanel";
import { TextPanel } from "./panels/TextPanel";

type Tab = "content" | "background" | "text";
type WorkspaceMode = "preview" | "timeline" | "settings";

export function EditorApp() {
  const { history, settings, update: updateSettings, undo: undoSettings, redo: redoSettings } = useSettingsHistory(loadSettings);
  const [surahs, setSurahs] = useState<SurahMeta[]>([]);
  const [ayahs, setAyahs] = useState<Ayah[]>([]);
  const [reciters, setReciters] = useState<Reciter[]>([]);
  const [translations, setTranslations] = useState<TranslationMeta[]>([]);
  const [backgrounds, setBackgrounds] = useState<BackgroundEntry[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [fonts, setFonts] = useState<FontCatalog | undefined>();
  const [health, setHealth] = useState<HealthReport | null>(null);
  const [tab, setTab] = useState<Tab>("content");
  const settingsScrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => { settingsScrollRef.current?.scrollTo({ top: 0 }); }, [tab]);
  const [workspaceMode, setWorkspaceMode] = useState<WorkspaceMode>("preview");
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saveState, setSaveState] = useState<"saving" | "saved" | "unavailable">("saved");
  const [activePresetId, setActivePresetId] = useState<string | null>(null);
  const [previewIndex, setPreviewIndex] = useState(0);
  const [job, setJob] = useState<JobSnapshot | null>(null);
  const [starting, setStarting] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [audioDur, setAudioDur] = useState<AudioDuration | null>(null);
  const [playhead, setPlayhead] = useState(0);
  const [seekGeneration, setSeekGeneration] = useState(0);
  const pollRef = useRef<(() => void) | null>(null);
  const [connectionError, setConnectionError] = useState<string | null>(null);

  const setSettings = useCallback((update: SetStateAction<EditorSettings>) => {
    updateSettings(update);
    setActivePresetId(null);
  }, [updateSettings]);

  const undo = useCallback(() => {
    undoSettings();
    setActivePresetId(null);
  }, [undoSettings]);

  const redo = useCallback(() => {
    redoSettings();
    setActivePresetId(null);
  }, [redoSettings]);

  const applyStylePreset = useCallback((preset: Preset) => {
    updateSettings((current) => applyPreset(current, preset));
    setActivePresetId(preset.id);
  }, [updateSettings]);

  // ---- data loading ----
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    (async () => {
      try {
        const [h, s, r, t, b, p, f] = await Promise.all([
          api.health(),
          api.surahs(),
          api.reciters(),
          api.translations(),
          api.backgrounds(),
          api.presets(),
          api.fonts(),
        ]);
        if (cancelled) return;
        setHealth(h);
        setSurahs(s.surahs);
        setReciters(r.reciters);
        setTranslations(t.translations);
        setBackgrounds(b.backgrounds);
        setPresets(p.presets);
        setFonts(f);
      } catch (e) {
        if (!cancelled) setLoadError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loadAttempt]);

  // verse text for current surah
  useEffect(() => {
    let cancelled = false;
    setAyahs([]);
    api
      .surah(settings.surah)
      .then((d) => {
        if (!cancelled) setAyahs(d.ayahs);
      })
      .catch((e: Error) => {
        if (!cancelled) setLoadError(`Could not load verses: ${e.message}`);
      });
    return () => {
      cancelled = true;
    };
  }, [settings.surah, loadAttempt]);

  // persist settings
  useEffect(() => {
    setSaveState("saving");
    const handle = window.setTimeout(() => {
      setSaveState(saveSettings(settings) ? "saved" : "unavailable");
    }, 180);
    return () => window.clearTimeout(handle);
  }, [settings]);

  // selected recitation length — drives background ranking
  useEffect(() => {
    let cancelled = false;
    setAudioDur(null);
    setPlayhead(0);
    setPreviewIndex(0);
    const handle = window.setTimeout(() => {
      api
        .audioDuration({
          surah: settings.surah,
          fromAyah: settings.fromAyah,
          toAyah: settings.toAyah,
          reciter: settings.reciter,
        })
        .then((d) => {
          if (!cancelled) setAudioDur(d);
        })
        .catch(() => {
          if (!cancelled) setAudioDur(null);
        });
    }, 280);
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [settings.surah, settings.fromAyah, settings.toAyah, settings.reciter]);

  // persist a single-clip timeline from the current background id
  useEffect(() => {
    if (!backgrounds.length) return;
    setSettings((s) => {
      if (s.background.clips?.length) return s;
      const entry = backgrounds.find((b) => b.id === s.background.id);
      if (!entry) return s;
      return { ...s, background: { ...s.background, clips: [makeClip(entry)] } };
    });
  }, [backgrounds]);

  // keep range valid for surah; keep preview index in range
  const surahMeta = useMemo(() => surahs.find((s) => s.number === settings.surah), [surahs, settings.surah]);
  useEffect(() => {
    if (!surahMeta) return;
    const max = surahMeta.ayahCount;
    // Clamp imported settings only. A surah change commits its range in the
    // same action below, so Undo can restore the previous selection exactly.
    setSettings((s) => {
      const fromAyah = Math.min(s.fromAyah, max);
      const toAyah = Math.min(Math.max(s.toAyah, fromAyah), max);
      return fromAyah === s.fromAyah && toAyah === s.toAyah ? s : { ...s, fromAyah, toAyah };
    });
  }, [settings.surah, surahMeta?.ayahCount]);

  const selectedAyahs = useMemo(
    () => ayahs.filter((a) => a.ayah >= settings.fromAyah && a.ayah <= settings.toAyah),
    [ayahs, settings.fromAyah, settings.toAyah],
  );
  useEffect(() => {
    prefetchQpcPages(selectedAyahs.map((a) => a.qpcMarker?.page));
  }, [selectedAyahs]);
  useEffect(() => {
    setPreviewIndex((i) => Math.min(Math.max(0, i), Math.max(0, selectedAyahs.length - 1)));
  }, [selectedAyahs.length]);

  const activeTranslation = translations.find((t) => t.id === settings.translation);
  const translationText = useMemo(() => {
    if (!activeTranslation?.languageCode) return null;
    const a = selectedAyahs[previewIndex];
    return a ? (a.translations[activeTranslation.languageCode] ?? null) : null;
  }, [activeTranslation, selectedAyahs, previewIndex]);

  const bgEntry = useMemo(
    () => backgrounds.find((b) => b.id === settings.background.id),
    [backgrounds, settings.background.id],
  );

  // ---- mutations ----
  const patch = useCallback((p: Partial<EditorSettings>) => setSettings((s) => ({ ...s, ...p })), []);
  const patchBg = useCallback(
    (p: Partial<EditorSettings["background"]>) =>
      setSettings((s) => ({ ...s, background: { ...s.background, ...p } })),
    [],
  );
  const patchText = useCallback(
    (p: Partial<EditorSettings["text"]>) => setSettings((s) => ({ ...s, text: { ...s.text, ...p } })),
    [],
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.matches("input, textarea, select, [contenteditable=true]")) return;
      if (event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo(); else undo();
      } else if (event.key.toLowerCase() === "y") {
        event.preventDefault();
        redo();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [redo, undo]);

  const moveTabFocus = (event: ReactKeyboardEvent<HTMLButtonElement>, tabs: readonly string[]) => {
    const index = tabs.indexOf(event.currentTarget.dataset.tab ?? "");
    if (index < 0) return;
    let next = index;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (index - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    const button = event.currentTarget.parentElement?.querySelector<HTMLButtonElement>(`[data-tab="${tabs[next]}"]`);
    button?.focus();
    button?.click();
  };

  const onFrom = (n: number) =>
    setSettings((s) => ({ ...s, fromAyah: n, toAyah: Math.max(n, s.toAyah) }));
  const onTo = (n: number) =>
    setSettings((s) => ({ ...s, toAyah: n, fromAyah: Math.min(n, s.fromAyah) }));

  const syncIndexFromTime = useCallback((t: number, dur: AudioDuration | null) => {
    const tl = dur ? timelineFromDuration(dur) : null;
    if (tl) setPreviewIndex(ayahIndexAtTime(tl, t));
  }, []);

  const seekPlayhead = useCallback((t: number) => {
    const next = Math.max(0, t);
    setPlayhead(next);
    setSeekGeneration((g) => g + 1);
    syncIndexFromTime(next, audioDur);
  }, [audioDur, syncIndexFromTime]);

  const onPreviewAyah = useCallback((i: number) => {
    setPreviewIndex(i);
    const tl = audioDur ? timelineFromDuration(audioDur) : null;
    if (tl) {
      setPlayhead(timeAtAyahIndex(tl, i));
      setSeekGeneration((g) => g + 1);
    }
  }, [audioDur]);

  const onUpload = async (file: File) => {
    const entry = await api.uploadBackground(file);
    setBackgrounds((prev) => [...prev, entry]);
    setSettings((s) => ({
      ...s,
      background: {
        ...s.background,
        id: entry.id,
        clips: [...ensureClips(s.background, backgrounds), makeClip(entry)],
      },
    }));
  };

  const onStockDownload = async (item: StockItem) => {
    const entry = await api.stockDownload(item); // backend saves + ffprobe-validates
    setBackgrounds((prev) => (prev.some((b) => b.id === entry.id) ? prev : [...prev, entry]));
    return entry;
  };

  // ---- render job ----
  const renderBlockers = [
    !surahMeta ? "Choose a valid surah" : null,
    selectedAyahs.length === 0 ? "Wait for the selected verses to load" : null,
    selectedAyahs.length > 30 ? "Select no more than 30 ayahs" : null,
    health && !health.ffmpeg.ok ? "Install FFmpeg and restart the app" : null,
    health && !health.dataOk ? "Restore the Quran text cache" : null,
    !health ? "Wait for the system check" : null,
  ].filter((item): item is string => Boolean(item));
  const canRender = renderBlockers.length === 0;

  const monitorRender = useCallback((jobId: string) => {
    pollRef.current?.();
    rememberRender(jobId);
    setConnectionError(null);
    setJob({ id: jobId, state: "queued", stage: "Connecting to render", progress: 0, detail: "", error: null, result: null });
    pollRef.current = pollRenderJob(jobId, api.job, (snapshot) => {
      setJob(snapshot);
      setConnectionError(null);
      if (snapshot.state !== "queued" && snapshot.state !== "running") {
        setStarting(false);
        // Keep the completed result reachable across a reload until the user
        // chooses Create Another. Failures/cancellations need no restoration.
        if (snapshot.state !== "succeeded") rememberRender(null);
      }
    }, (message) => {
      setConnectionError(`Reconnecting to render status. Your render may still be running. ${message}`);
    }, () => {
      setStarting(false);
      rememberRender(null);
      setJob({ id: jobId, state: "failed", stage: "Render status unavailable", progress: 0, detail: "",
        error: "The server no longer has this render. It may have restarted. Check the output folder before starting again.", result: null });
    });
  }, []);

  const startRender = async () => {
    if (starting || job?.state === "queued" || job?.state === "running") return;
    setStarting(true);
    setJob(null);
    setConnectionError(null);
    try {
      const { jobId } = await api.render(settings);
      monitorRender(jobId);
      setWorkspaceMode("preview");
    } catch (e) {
      setStarting(false);
      setJob({
        id: "?", state: "failed", stage: "Could not start", progress: 0, detail: "",
        error: e instanceof Error ? e.message : String(e), result: null,
      });
    }
  };

  const cancelRender = async () => {
    if (!job || !job.id || job.id === "?") return;
    try {
      await api.cancelJob(job.id);
    } catch {
      setConnectionError("Could not send the cancel request. Reconnect and try Cancel again.");
    }
  };

  useEffect(() => {
    const id = recalledRender();
    if (id) monitorRender(id);
    return () => pollRef.current?.();
  }, [monitorRender]);

  const busy = job?.state === "queued" || job?.state === "running";

  const surahLabel = surahMeta
    ? `${surahMeta.englishName} · ${surahMeta.number} · ${settings.fromAyah}–${settings.toAyah}`
    : "";
  const reciterPerson =
    reciters.find((r) => r.versions?.some((v) => v.id === settings.reciter)) ??
    reciters.find((r) => r.id === settings.reciter);
  const reciterVersion = reciterPerson?.versions?.find((v) => v.id === settings.reciter);
  const reciterLabel = reciterPerson
    ? reciterPerson.versions && reciterPerson.versions.length > 1 && reciterVersion
      ? `${reciterPerson.name} · ${reciterVersion.label}`
      : reciterPerson.name
    : settings.reciter;
  const fmt = platformPreset(settings.platform);

  const durationLabel = audioDur
    ? `${fmtDuration(audioDur.duration)}${audioDur.estimated ? " est." : ""}`
    : null;
  const orientLabel =
    fmt.orientation === "portrait" ? "Vertical" : fmt.orientation === "landscape" ? "Landscape" : "Square";

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <a href="#preview" className="skip-link">Skip to preview</a>
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line px-3 lg:h-14 lg:px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <LogoMark className="h-9 w-9 shrink-0 text-gold" title="Quran Video Studio" />
          <div className="min-w-0 leading-tight">
            <h1 className="truncate text-[13px] font-semibold tracking-wide text-ink lg:text-[14px]">
              Quran Video Studio
            </h1>
            <p className="hidden truncate text-[12px] text-ink-3 sm:block">
              {fmt.label} · {fmt.width}×{fmt.height} · {fmt.aspect}
            </p>
          </div>
        </div>
        <div className="ms-auto flex items-center gap-2 text-[12px] text-ink-3">
          <span aria-live="polite" className="hidden sm:inline">{saveState === "saved" ? "Saved locally" : saveState === "unavailable" ? "Session only · storage unavailable" : "Saving…"}</span>
          <button type="button" className="qvs-icon-btn" onClick={undo} disabled={!history.past.length} aria-label="Undo" title="Undo (Ctrl+Z)">↶</button>
          <button type="button" className="qvs-icon-btn" onClick={redo} disabled={!history.future.length} aria-label="Redo" title="Redo (Ctrl+Y)">↷</button>
          <SystemStatus health={health} />
        </div>
      </header>

      {health && !health.ffmpeg.ok ? (
        <div role="alert" className="border-b border-danger/40 bg-danger/10 px-4 py-2 text-[13px] text-danger">
          FFmpeg was not found — video export is unavailable.{" "}
          {health.ffmpeg.error ?? "Install it (e.g. winget install Gyan.FFmpeg), then restart the app."}
        </div>
      ) : null}
      {health && !health.dataOk ? (
        <div role="alert" className="border-b border-danger/40 bg-danger/10 px-4 py-2 text-[13px] text-danger">
          Quran text cache missing — {health.dataError}
        </div>
      ) : null}
      {loadError ? (
        <div role="alert" className="flex items-center justify-between gap-3 border-b border-danger/40 bg-danger/10 px-4 py-2 text-[13px] text-danger">
          <span>{loadError} - is the backend running on port 8000?</span>
          <button type="button" onClick={() => setLoadAttempt((n) => n + 1)} className="shrink-0 font-semibold underline">Retry</button>
        </div>
      ) : null}

      <nav aria-label="Workspace">
        <div className="qvs-workspace-nav" role="tablist" aria-label="Workspace view">
        {(["preview", "timeline", "settings"] as WorkspaceMode[]).map((mode) => (
          <button key={mode} type="button" role="tab" data-tab={mode} aria-selected={workspaceMode === mode}
            tabIndex={workspaceMode === mode ? 0 : -1} onKeyDown={(e) => moveTabFocus(e, ["preview", "timeline", "settings"])}
            onClick={() => setWorkspaceMode(mode)}>{mode[0].toUpperCase() + mode.slice(1)}</button>
        ))}
        </div>
      </nav>

      {loading ? (
        <div className="qvs-loading" role="status" aria-live="polite"><span className="qvs-spinner" aria-hidden="true" />Loading your workspace...</div>
      ) : null}

      <main className={`qvs-workspace flex min-h-0 flex-1 flex-col lg:flex-row ${loading ? "invisible" : ""}`}>
        <div className={`qvs-left-workspace flex min-h-0 min-w-0 flex-col lg:min-h-0 lg:flex-1 ${workspaceMode === "settings" ? "qvs-mobile-hidden" : ""}`}>
          <div className={`qvs-preview-surface ${workspaceMode !== "preview" ? "qvs-mobile-hidden" : ""}`}>
          <PreviewStage
            surahMeta={surahMeta}
            ayahs={selectedAyahs}
            previewIndex={previewIndex}
            onPreviewIndexChange={onPreviewAyah}
            translationText={translationText}
            translationLanguageCode={activeTranslation?.languageCode}
            translationDirection={(activeTranslation?.direction as "ltr" | "rtl" | "auto" | undefined)}
            translationId={settings.translation}
            fadeMs={settings.fadeMs}
            text={settings.text}
            bgEntry={bgEntry}
            backgrounds={backgrounds}
            bgSettings={settings.background}
            playhead={playhead}
            audioDuration={audioDur?.duration ?? 0}
            onPlayhead={setPlayhead}
            onSeek={seekPlayhead}
            seekGeneration={seekGeneration}
            job={job}
            onCancelRender={cancelRender}
            renderConnectionError={connectionError}
            onReset={() => { rememberRender(null); setJob(null); }}
            selection={{
              surah: settings.surah,
              fromAyah: settings.fromAyah,
              toAyah: settings.toAyah,
              reciter: settings.reciter,
            }}
            platform={settings.platform}
          />
          </div>
          <div className={`qvs-timeline-surface ${workspaceMode !== "timeline" ? "qvs-mobile-hidden" : ""}`}>
          <BackgroundTimeline
            backgrounds={backgrounds}
            settings={settings.background}
            onChange={patchBg}
            audioDuration={audioDur?.duration ?? null}
            playhead={playhead}
            onSeek={seekPlayhead}
            onOpenLibrary={() => { setTab("background"); setWorkspaceMode("settings"); }}
          />
          </div>
        </div>

        <aside
          className={`qvs-settings-surface min-h-0 w-full flex-1 flex-col border-t border-line bg-surface lg:w-[26rem] lg:flex-none lg:border-s lg:border-t-0 xl:w-[28rem] ${workspaceMode !== "settings" ? "qvs-mobile-hidden" : ""}`}
          aria-label="Video settings"
        >
          <details className="shrink-0 border-b border-line px-4 py-2.5">
            <summary className="cursor-pointer text-[13px] font-medium text-ink">
              Format &amp; export
              <span className="ms-2 text-[12px] font-normal text-ink-3">{fmt.label} · {settings.resolution === "uhd" ? "4K" : settings.resolution === "light" ? "Light" : "1080p"}</span>
            </summary>
            <div className="mt-3 max-h-[38dvh] overflow-y-auto scroll-thin">
            <ol className="mb-3 grid grid-cols-3 gap-1" aria-label="Setup progress">
              <li className={`qvs-step ${selectedAyahs.length > 0 && selectedAyahs.length <= 30 ? "is-complete" : ""}`}><span>1</span> Content</li>
              <li className={`qvs-step ${settings.background.clips?.length ? "is-complete" : ""}`}><span>2</span> Visuals</li>
              <li className={`qvs-step ${canRender ? "is-complete" : ""}`}><span>3</span> Ready</li>
            </ol>
            <div className="mb-1.5 flex items-baseline justify-between gap-2">
              <h2 className="qvs-kicker">Video format</h2>
              <span className="text-[12px] text-ink-3">{orientLabel}</span>
            </div>
            <div className="grid min-w-0 grid-cols-1 gap-2">
              <select
                value={settings.platform}
                onChange={(e) => patch({ platform: e.target.value })}
                aria-label="Video format"
                className="qvs-input min-w-0 flex-1"
              >
                {PLATFORM_ORDER.map((p) => {
                  const m = PLATFORM_PRESETS[p];
                  const orient =
                    m.orientation === "portrait" ? "Vertical" :
                    m.orientation === "landscape" ? "Landscape" : "Square";
                  return (
                    <option key={p} value={p}>
                      {m.label} · {m.width}×{m.height} · {m.aspect} · {orient}
                    </option>
                  );
                })}
              </select>
              <select
                value={settings.resolution}
                onChange={(e) => patch({ resolution: e.target.value as "light" | "fhd" | "uhd" })}
                aria-label="Export resolution"
                title="1080p recommended for social platforms. Light reduces detail; 4K requires higher-resolution source media."
                className="qvs-input"
              >
                <option value="light">{Math.round(fmt.width / 2)}×{Math.round(fmt.height / 2)} · Light</option>
                <option value="fhd">{fmt.width}×{fmt.height}</option>
                <option value="uhd">{fmt.width * 2}×{fmt.height * 2} · 4K</option>
              </select>
            </div>
            {settings.resolution !== "light" && (
              <label className="mt-2 flex min-h-8 cursor-pointer select-none items-center gap-2" title="Also save a smaller file for messaging. Use the full-resolution MP4 for social uploads.">
                <input
                  type="checkbox"
                  checked={settings.withLight}
                  onChange={(e) => patch({ withLight: e.target.checked })}
                  className="h-3.5 w-3.5 accent-gold"
                />
                <span className="text-[12px] text-ink-2">
                  Also export Light copy · {Math.round(fmt.width / 2)}×{Math.round(fmt.height / 2)}
                </span>
              </label>
            )}
            <div className="mt-2 flex items-center gap-2">
              <span className="shrink-0 text-[12px] text-ink-3">Quality</span>
              <div role="radiogroup" aria-label="Export quality" className="qvs-seg flex-1">
                {([
                  ["small", "Small file"],
                  ["high", "Standard"],
                  ["social", "Social"],
                  ["max", "Best"],
                ] as ["small" | "high" | "social" | "max", string][]).map(([q, label]) => (
                  <button
                    key={q}
                    type="button"
                    role="radio"
                    aria-checked={settings.quality === q}
                    title={
                      q === "small"
                        ? "More compression and less detail; use Standard or Best for publishing"
                        : q === "social"
                          ? "High-quality upload master for TikTok, Reels and YouTube Shorts"
                        : q === "max"
                          ? "Maximum quality (larger file, slower render)"
                          : "Balanced quality and size for local playback"
                    }
                    onClick={() => patch({ quality: q })}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {settings.quality === "social" ? <p className="mt-2 text-[12px] leading-relaxed text-ink-2">
              Clean detail for TikTok, Reels and Shorts to re-encode. Download the full-resolution MP4 for upload.
              {settings.resolution === "light" ? <button type="button" className="ms-1 underline underline-offset-2 text-gold" onClick={() => patch({ resolution: "fhd" })}>Use 1080p for social uploads</button> : null}
            </p> : null}

            <h2 className="qvs-kicker mt-3 mb-1.5">Style preset</h2>
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Style preset">
              <span className={`min-h-8 rounded-xs border px-2.5 py-1 text-[12px] font-medium ${activePresetId === null ? "border-gold bg-gold/15 text-gold" : "border-line text-ink-3"}`}>Custom</span>
              {presets.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  role="radio"
                  aria-checked={activePresetId === p.id}
                  title={p.description}
                  onClick={() => applyStylePreset(p)}
                  className={`min-h-8 rounded-xs border px-2.5 py-1 text-[12px] font-medium transition-colors ${activePresetId === p.id ? "border-gold bg-gold/15 text-gold" : "border-line bg-surface-2 text-ink-2 hover:border-gold/60 hover:text-ink"}`}
                >
                  {p.name}
                </button>
              ))}
            </div>
            </div>
          </details>

          <div className="border-b border-line px-4 py-2">
            <div role="tablist" aria-label="Settings sections" className="qvs-seg">
              {([
                ["content", "Content"],
                ["background", "Background"],
                ["text", "Text"],
              ] as [Tab, string][]).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={tab === id}
                  aria-controls={`panel-${id}`}
                  tabIndex={tab === id ? 0 : -1}
                  data-tab={id}
                  id={`tab-${id}`}
                  onKeyDown={(e) => moveTabFocus(e, ["content", "background", "text"])}
                  onClick={() => setTab(id)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div
            ref={settingsScrollRef}
            className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-4"
          >
            <div
              id="panel-content"
              role="tabpanel"
              tabIndex={0}
              aria-labelledby="tab-content"
              hidden={tab !== "content"}
            >
              <ContentPanel
                surahs={surahs}
                surah={settings.surah}
                onSurah={(n) => patch({ surah: n, fromAyah: 1, toAyah: Math.min(7, surahs.find((s) => s.number === n)?.ayahCount ?? 7) })}
                fromAyah={settings.fromAyah}
                toAyah={settings.toAyah}
                onFrom={onFrom}
                onTo={onTo}
                ayahCount={surahMeta?.ayahCount ?? Math.max(settings.toAyah, settings.fromAyah, 1)}
                reciters={reciters}
                reciter={settings.reciter}
                onReciter={(id) => patch({ reciter: id })}
                translations={translations}
                translation={settings.translation}
                onTranslation={(id) => patch({ translation: id })}
                audioDuration={audioDur}
              />
            </div>
            <div
              id="panel-background"
              role="tabpanel"
              tabIndex={0}
              aria-labelledby="tab-background"
              hidden={tab !== "background"}
            >
              <BackgroundPanel
                backgrounds={backgrounds}
                settings={settings.background}
                onChange={patchBg}
                onUpload={onUpload}
                onDownload={onStockDownload}
                platform={settings.platform}
                resolution={settings.resolution}
                audioDuration={audioDur?.duration ?? null}
              />
            </div>
            <div
              id="panel-text"
              role="tabpanel"
              tabIndex={0}
              aria-labelledby="tab-text"
              hidden={tab !== "text"}
            >
              <TextPanel
                text={settings.text}
                onChange={patchText}
                fonts={fonts}
              />
            </div>
          </div>

          <div className="border-t border-line bg-surface px-4 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <div className="mb-2 flex items-baseline justify-between gap-2 text-[12px] text-ink-3">
              <span className="truncate">{surahLabel}</span>
              <span className="shrink-0 tabular-nums">
                {durationLabel ? `${durationLabel} · ` : ""}
                {reciterLabel}
              </span>
            </div>
            {!busy ? (
              <div className={`mb-2 text-[12px] ${canRender ? "text-ok" : "rounded-sm border border-line px-2.5 py-2 text-ink-3"}`}>
                <p className="font-medium">{canRender ? "Ready to render" : "Render needs attention"}</p>
                {renderBlockers.length ? <ul className="mt-1 list-disc ps-4">{renderBlockers.map((item) => <li key={item}>{item}</li>)}</ul> : null}
              </div>
            ) : null}
            {busy ? (
              <div className="flex flex-col gap-2">
                <div
                  className="h-1.5 w-full overflow-hidden rounded-full bg-line"
                  role="progressbar"
                  aria-valuenow={Math.round((job?.progress ?? 0) * 100)}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label="Render progress"
                >
                  <div
                    className="h-full rounded-full bg-gold transition-[width] duration-300"
                    style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }}
                  />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <p aria-live="polite" className="truncate text-[13px] text-ink">
                    {job?.stage} — {Math.round((job?.progress ?? 0) * 100)}%
                    {job?.detail ? <span className="text-ink-3"> · {job.detail}</span> : null}
                  </p>
                  <button
                    type="button"
                    onClick={cancelRender}
                    className="qvs-btn qvs-btn-ghost h-8 shrink-0 px-2.5 text-[12px] hover:border-danger/60 hover:text-danger"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                disabled={!canRender || starting}
                onClick={startRender}
                aria-busy={starting}
                className="qvs-btn qvs-btn-primary h-11 w-full text-[14px]"
              >
                {starting ? "Starting…" : job?.state === "failed" ? "Retry Render" : "Generate Video"}
              </button>
            )}
            {connectionError ? <p role="status" className="mt-2 text-[12px] text-gold">{connectionError}</p> : null}
            {job?.state === "failed" && job.error ? (
              <p role="alert" className="mt-2 break-words text-[12px] leading-snug text-danger">
                {job.error}
              </p>
            ) : null}
            {job?.state === "canceled" ? (
              <p className="mt-2 text-[12px] text-ink-3">Render canceled.</p>
            ) : null}
          </div>
        </aside>
      </main>
      {workspaceMode !== "settings" && !loading ? <div className="flex shrink-0 items-center gap-3 border-t border-line bg-surface px-3 py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] lg:hidden">
        <button type="button" className="qvs-btn qvs-btn-ghost px-3" onClick={() => setWorkspaceMode("settings")}>Edit settings</button>
        <span className="min-w-0 flex-1 truncate text-[11px] text-ink-3">{busy ? `${Math.round((job?.progress ?? 0) * 100)}% rendered` : durationLabel ? `${durationLabel} · ${settings.resolution === "uhd" ? "4K" : settings.resolution === "light" ? "Light" : "1080p"}` : surahLabel}</span>
        <button type="button" className="qvs-btn qvs-btn-primary px-4" disabled={!busy && (!canRender || starting)} onClick={busy ? cancelRender : startRender} title={!canRender && !busy ? renderBlockers.join(". ") : undefined}>{busy ? "Cancel render" : starting ? "Starting…" : "Generate"}</button>
      </div> : null}
    </div>
  );
}

function SystemStatus({ health }: { health: HealthReport | null }) {
  if (!health) return <span>checking system…</span>;
  const items: [string, boolean][] = [
    ["FFmpeg", health.ffmpeg.ok],
    ["Quran data", health.dataOk],
  ];
  return (
    <>
      {items.map(([label, ok]) => (
        <span
          key={label}
          className="flex items-center gap-1"
          role="img"
          aria-label={`${label} ${ok ? "ready" : "unavailable"}`}
        >
          <span aria-hidden="true" className={`inline-block h-1.5 w-1.5 rounded-full ${ok ? "bg-ok" : "bg-danger"}`} />
          <span aria-hidden="true" className="hidden sm:inline">{label}</span>
        </span>
      ))}
    </>
  );
}
