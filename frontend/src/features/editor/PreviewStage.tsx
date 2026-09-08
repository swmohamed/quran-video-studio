import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type {
  Ayah,
  BackgroundEntry,
  BackgroundSettings,
  JobSnapshot,
  PreviewTimeline,
  PreviewLayout,
  SurahMeta,
  TextSettings,
  VersesSeg,
} from "../../types";
import { VersePreview } from "./VersePreview";
import { captureExportFrame, ExportFrameInspector, type ExportFrame } from "./ExportFrameInspector";
import { HighQualityVideo } from "./HighQualityVideo";
import { api } from "../../lib/api";
import { SAFE_ZONES, platformPreset } from "../../lib/formats";
import { fmtDuration } from "../../lib/time";

export type SafePlatform = keyof typeof SAFE_ZONES;
type PreviewMode = "static" | "preparing" | "playing";

const previewLayoutCache = new Map<string, PreviewLayout>();
const PREVIEW_LAYOUT_CACHE_LIMIT = 48;

function cachePreviewLayout(key: string, layout: PreviewLayout) {
  // Manual typography controls can produce many unique layout requests in one
  // session. Keep recently-used previews responsive without retaining every
  // intermediate slider value indefinitely.
  previewLayoutCache.delete(key);
  previewLayoutCache.set(key, layout);
  if (previewLayoutCache.size > PREVIEW_LAYOUT_CACHE_LIMIT) {
    const oldest = previewLayoutCache.keys().next().value;
    if (oldest) previewLayoutCache.delete(oldest);
  }
}

function segmentIndexAt(timeline: PreviewTimeline, time: number): number {
  if (!timeline.segments.length) return 0;
  if (timeline.mode === "surah") {
    let index = 0;
    timeline.segments.forEach((segment, i) => { if (time >= (segment.at ?? 0)) index = i; });
    return index;
  }
  let cursor = 0;
  for (let i = 0; i < timeline.segments.length; i++) {
    cursor += timeline.segments[i].duration ?? 0;
    if (time < cursor) return i;
  }
  return timeline.segments.length - 1;
}

function fmtTime(s: number): string {
  return fmtDuration(s);
}

export function PreviewStage({
  surahMeta,
  ayahs,
  previewIndex,
  onPreviewIndexChange,
  translationText,
  text,
  bgEntry,
  backgrounds,
  bgSettings,
  playhead,
  audioDuration,
  onPlayhead,
  onSeek,
  seekGeneration,
  job,
  onReset,
  onCancelRender,
  renderConnectionError,
  selection,
  platform: formatId = "tiktok",
  translationLanguageCode,
  translationDirection,
  translationId,
  fadeMs = 120,
}: {
  surahMeta: SurahMeta | undefined;
  ayahs: Ayah[];
  previewIndex: number;
  onPreviewIndexChange: (i: number) => void;
  translationText: string | null;
  text: TextSettings;
  bgEntry: BackgroundEntry | undefined;
  backgrounds: BackgroundEntry[];
  bgSettings: BackgroundSettings;
  playhead: number;
  audioDuration: number;
  onPlayhead: (t: number) => void;
  onSeek: (t: number) => void;
  seekGeneration: number;
  job: JobSnapshot | null;
  onReset: () => void;
  onCancelRender?: () => void;
  renderConnectionError?: string | null;
  selection: { surah: number; fromAyah: number; toAyah: number; reciter: string };
  platform?: string;
  translationLanguageCode?: string | null;
  translationDirection?: "ltr" | "rtl" | "auto" | null;
  translationId?: string;
  fadeMs?: number;
}) {
  const preset = platformPreset(formatId);
  const STAGE_W = preset.width;
  const STAGE_H = preset.height;
  const zonesForFormat = SAFE_ZONES[formatId];

  const wrapRef = useRef<HTMLDivElement>(null);
  const sectionRef = useRef<HTMLElement>(null);
  const [fullscreen, setFullscreen] = useState(false);
  useEffect(() => {
    const sync = () => setFullscreen(document.fullscreenElement === sectionRef.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  const [scale, setScale] = useState(0.3);
  const [safeZone, setSafeZone] = useState(false);
  const [platform, setPlatform] = useState<SafePlatform>("tiktok");

  // ---- live playback state ----
  const [mode, setMode] = useState<PreviewMode>("static");
  const [timeline, setTimeline] = useState<PreviewTimeline | null>(null);
  const [playIndex, setPlayIndex] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [playError, setPlayError] = useState<string | null>(null);
  const [layout, setLayout] = useState<PreviewLayout | null>(null);
  const timerRef = useRef<number | null>(null);
  const genRef = useRef(0);
  const rafRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const playbackRef = useRef<{ stop: () => void; seek?: (time: number) => void } | null>(null);
  const stopRef = useRef<() => void>(() => {});

  const selKey = `${selection.surah}:${selection.fromAyah}-${selection.toAyah}:${selection.reciter}`;
  const inferredTranslationCode = translationLanguageCode ?? (() => {
    if (!translationText) return null;
    const active = ayahs[previewIndex];
    return active ? Object.keys(active.translations).find((key) => active.translations[key] === translationText) ?? null : null;
  })();
  const layoutKey = JSON.stringify({ selKey, text, width: STAGE_W, height: STAGE_H, translationId, inferredTranslationCode });

  useLayoutEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const resize = () => {
      const styles = window.getComputedStyle(el);
      const w = el.clientWidth - parseFloat(styles.paddingInlineStart) - parseFloat(styles.paddingInlineEnd);
      const h = el.clientHeight - parseFloat(styles.paddingBlockStart) - parseFloat(styles.paddingBlockEnd);
      if (!(w > 0) || !(h > 0)) return;
      const next = Math.min(w / STAGE_W, h / STAGE_H);
      setScale((current) => Math.abs(current - next) > 0.0005 ? next : current);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    return () => ro.disconnect();
  }, [STAGE_W, STAGE_H]);

  useEffect(() => {
    try {
      setSafeZone(localStorage.getItem("qvs.preview.safeZone") === "1");
      const p = localStorage.getItem("qvs.preview.platform") as SafePlatform | null;
      if (p && p in SAFE_ZONES) setPlatform(p);
    } catch { /* noop */ }
  }, []);

  // follow the selected video format: social formats have their own zones
  useEffect(() => {
    if (formatId && formatId in SAFE_ZONES) setPlatform(formatId as SafePlatform);
  }, [formatId]);

  const toggleSafeZone = () => {
    setSafeZone((v) => {
      try {
        localStorage.setItem("qvs.preview.safeZone", v ? "0" : "1");
      } catch { /* noop */ }
      return !v;
    });
  };

  const choosePlatform = (p: SafePlatform) => {
    setPlatform(p);
    try {
      localStorage.setItem("qvs.preview.platform", p);
    } catch { /* noop */ }
  };

  useEffect(() => {
    if (!ayahs.length) {
      setLayout(null);
      return;
    }
    const cached = previewLayoutCache.get(layoutKey);
    if (cached) {
      setLayout(cached);
      return;
    }
    const controller = new AbortController();
    setLayout(null);
    void api.previewLayout({
      ...selection,
      width: STAGE_W,
      height: STAGE_H,
      text,
      translationId,
      translationLanguageCode: inferredTranslationCode,
      ayahs: ayahs.map((ayah) => ({
        surah: ayah.surah,
        ayah: ayah.ayah,
        arabic: ayah.arabic,
        translationText: inferredTranslationCode ? ayah.translations[inferredTranslationCode] ?? null : null,
      })),
    }, controller.signal).then((next) => {
      const required = [next.cardLeft, next.cardTop, next.cardWidth, next.cardHeight, next.arabicFontSize, next.translationFontSize];
      if (!required.every(Number.isFinite)) throw new Error("Preview layout response is incomplete");
      cachePreviewLayout(layoutKey, next);
      setLayout(next);
    }).catch((error: unknown) => {
      if (!(error instanceof DOMException && error.name === "AbortError")) setLayout(null);
    });
    return () => controller.abort();
  }, [layoutKey]);

  // stop playback when selection changes
  useEffect(() => {
    stopRef.current();
  }, [selKey]);

  useEffect(() => {
    if (job?.state === "succeeded") stopRef.current();
  }, [job?.state]);

  // Keep an active stream aligned when the timeline is scrubbed. WebAudio
  // sources cannot seek, so that mode is safely stopped; streamed surah audio can.
  useEffect(() => {
    if (seekGeneration <= 0 || mode === "static") return;
    const handle = playbackRef.current;
    if (handle?.seek) {
      handle.seek(playhead);
      setElapsed(playhead);
    } else {
      stopRef.current();
    }
  }, [seekGeneration]);

  // cleanup on unmount
  useEffect(() => {
    return () => {
      stopRef.current();
    };
  }, []);

  const stopPlayback = useCallback(() => {
    genRef.current++;
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = null;
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
    abortRef.current?.abort();
    abortRef.current = null;
    const handle = playbackRef.current;
    playbackRef.current = null;
    if (handle) handle.stop();
    setMode("static");
    setElapsed(0);
  }, []);
  stopRef.current = stopPlayback;

  /** Timer-based advance for estimated (silent) timelines. */
  const playSegmentTimed = useCallback(
    (tl: PreviewTimeline, i: number, initialOffset = 0) => {
      const segs = tl.segments as VersesSeg[];
      if (i >= segs.length) {
        stopPlayback();
        return;
      }
      const gen = ++genRef.current;
      setPlayIndex(i);
      const seg = segs[i];
      const before = segs.slice(0, i).reduce((acc, s) => acc + s.duration, 0);
      const offsetInSegment = Math.max(0, Math.min(seg.duration, initialOffset - before));
      const t0 = performance.now() - offsetInSegment * 1000;
      const tick = () => {
        if (genRef.current !== gen) return;
        const next = before + Math.min(seg.duration, (performance.now() - t0) / 1000);
        setElapsed(next);
        onPlayhead(next);
        rafRef.current = requestAnimationFrame(tick);
      };
      rafRef.current = requestAnimationFrame(tick);
      timerRef.current = window.setTimeout(() => {
        if (genRef.current !== gen) return;
        playSegmentTimed(tl, i + 1);
      }, Math.max(0, seg.duration - offsetInSegment) * 1000);
    },
    [stopPlayback, onPlayhead],
  );

  /**
   * Gapless recitation playback that mirrors the export pipeline exactly:
   * the backend returns per-ayah offset/duration (encoder padding removed,
   * natural reciter pauses preserved); we decode each verse once and
   * schedule the trimmed spans back-to-back on one AudioContext clock.
   */
  const playGapless = useCallback(async (tl: PreviewTimeline, startAt: number, signal: AbortSignal) => {
    const segs = tl.segments as VersesSeg[];
    const AC: typeof AudioContext =
      window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new AC();
    const nodes: AudioBufferSourceNode[] = [];
    let stopped = false;
    const handle = {
      stop: () => {
        stopped = true;
        for (const n of nodes) {
          try {
            n.stop();
          } catch { /* already ended */ }
        }
        ctx.close().catch(() => undefined);
      },
    };
    playbackRef.current = handle;

    await ctx.resume();
    const buffers: AudioBuffer[] = [];
    for (const seg of segs) {
      const resp = await fetch(seg.audioUrl, { signal });
      if (!resp.ok) throw new Error(`audio fetch ${resp.status}`);
      const bytes = await resp.arrayBuffer();
      buffers.push(await ctx.decodeAudioData(bytes));
    }
    if (stopped) return;

    // schedule the processed spans contiguously (same boundaries as the render)
    const lead = 0.08;
    const t0 = ctx.currentTime + lead;
    const starts: number[] = [];
    let t = t0;
    let before = 0;
    segs.forEach((seg, i) => {
      const skip = Math.max(0, Math.min(seg.duration, startAt - before));
      const remaining = seg.duration - skip;
      starts.push(remaining > 0 ? t : Number.POSITIVE_INFINITY);
      if (remaining > 0) {
        const src = ctx.createBufferSource();
        src.buffer = buffers[i];
        src.connect(ctx.destination);
        src.start(t, seg.offset + skip, remaining);
        nodes.push(src);
        t += remaining;
      }
      before += seg.duration;
    });
    const total = Math.max(startAt, tl.total);
    const gen = ++genRef.current;
    const tick = () => {
      if (genRef.current !== gen || stopped) return;
      const elapsed = startAt + ctx.currentTime - t0;
      if (elapsed <= 0) {
        rafRef.current = requestAnimationFrame(tick);
        return;
      }
      const now = Math.min(total, Math.max(0, elapsed));
      setElapsed(now);
      onPlayhead(now);
      // current segment = last scheduled start we have passed
      let segIdx = 0;
      for (let k = 0; k < starts.length; k++) {
        if (elapsed >= startAt + starts[k] - t0) segIdx = k;
      }
      setPlayIndex((prev) => (prev === segIdx ? prev : segIdx));
      if (elapsed < total + 0.25) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        stopPlayback();
      }
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [stopPlayback, onPlayhead]);

  /**
   * Continuous full-surah mode: ONE audio stream, seeked to the range start.
   * Nothing is stitched — the browser streams the exact same continuous
   * recording the render slices, so pauses/breaths are the original ones.
   */
  const playSurah = useCallback(async (tl: PreviewTimeline, startAt: number) => {
    if (!tl.url || tl.offset === undefined || tl.duration === undefined) {
      throw new Error("surah timeline missing url/offset");
    }
    const audio = new Audio();
    audio.preload = "auto";
    audio.src = tl.url;
    let stopped = false;
    let cancelMetadataWait = () => {};
    const handle = {
      stop: () => {
        stopped = true;
        cancelMetadataWait();
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
      },
      seek: (time: number) => {
        audio.currentTime = tl.offset! + Math.max(0, Math.min(tl.duration!, time));
      },
    };
    playbackRef.current = handle;

    await new Promise<void>((resolve, reject) => {
      let timeout: number | null = null;
      const cleanup = () => {
        audio.removeEventListener("loadedmetadata", ok);
        audio.removeEventListener("error", fail);
        if (timeout !== null) window.clearTimeout(timeout);
        cancelMetadataWait = () => {};
      };
      cancelMetadataWait = cleanup;
      const ok = () => { cleanup(); resolve(); };
      const fail = () => { cleanup(); reject(new Error("surah audio failed to load")); };
      audio.addEventListener("loadedmetadata", ok);
      audio.addEventListener("error", fail);
      audio.load();
      timeout = window.setTimeout(() => { cleanup(); reject(new Error("surah audio load timeout")); }, 20000);
    });
    if (stopped) return;

    audio.currentTime = tl.offset + startAt;
    await audio.play();

    const boundaries = tl.segments.map((s) => ({ ayah: s.ayah, at: s.at ?? 0 }));
    const gen = ++genRef.current;
    const tick = () => {
      if (genRef.current !== gen || stopped) return;
      const elapsed = audio.currentTime - tl.offset!;
      if (elapsed < 0) {
        rafRef.current = requestAnimationFrame(tick);
        return;
      }
      const now = Math.min(tl.duration!, Math.max(0, elapsed));
      setElapsed(now);
      onPlayhead(now);
      let segIdx = 0;
      for (let k = 0; k < boundaries.length; k++) {
        if (elapsed >= boundaries[k].at) segIdx = k;
      }
      setPlayIndex((prev) => (prev === segIdx ? prev : segIdx));
      if (elapsed < tl.duration! - 0.05) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        stopPlayback();
      }
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [stopPlayback, onPlayhead]);

  const startPlayback = async () => {
    setPlayError(null);
    setMode("preparing");
    const requestedStart = Math.max(0, Math.min(playhead, audioDuration || playhead));
    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;
    const requestGeneration = ++genRef.current;
    let tl: PreviewTimeline | null = null;
    try {
      tl = await api.previewTimeline(selection, controller.signal);
      if (controller.signal.aborted || requestGeneration !== genRef.current) return;
    } catch (e) {
      if (controller.signal.aborted || requestGeneration !== genRef.current) return;
      // offline / download failed -> estimated pacing so the preview still plays
      const estimated: PreviewTimeline = {
        mode: "verses",
        surah: selection.surah,
        reciter: selection.reciter,
        estimated: true,
        total: 0,
        segments: ayahs.map((a) => {
          const words = a.arabic.trim().split(/\s+/).length;
          return {
            ayah: a.ayah,
            offset: 0,
            duration: Math.min(9, Math.max(2.5, 1.4 + words * 0.55)),
            audioUrl: "",
          };
        }),
      };
      estimated.total = Math.round((estimated.segments as VersesSeg[]).reduce((s, x) => s + x.duration, 0) * 10) / 10;
      setTimeline(estimated);
      setPlayError(
        e instanceof Error && e.message ? e.message : "Could not prepare recitation audio.",
      );
      if (controller.signal.aborted || requestGeneration !== genRef.current) return;
      const estimatedStart = Math.min(requestedStart, estimated.total);
      const estimatedIndex = segmentIndexAt(estimated, estimatedStart);
      setMode("playing");
      playSegmentTimed(estimated, estimatedIndex, estimatedStart);
      return;
    }
    setTimeline(tl);
    // Timeline metadata is authoritative. A prior selection, a changed
    // reciter, or a rounded duration must never start preview past its end.
    const startAt = Math.min(requestedStart, tl.total);
    try {
      const startIndex = segmentIndexAt(tl, startAt);
      setPlayIndex(startIndex);
      if (tl.mode === "surah") {
        await playSurah(tl, startAt);
      } else {
        await playGapless(tl, startAt, controller.signal);
      }
      if (!controller.signal.aborted) setMode("playing");
    } catch (error) {
      if (controller.signal.aborted) return;
      // decode/playback problem (e.g. unsupported codec): fall back to measured timers
      stopRef.current();
      setMode("playing");
      playSegmentTimed(tl, segmentIndexAt(tl, startAt), startAt);
    }
  };

  const current = mode === "playing" && timeline ? ayahs[playIndex] : ayahs[previewIndex];
  const currentTranslation = current && inferredTranslationCode
    ? current.translations[inferredTranslationCode] ?? translationText
    : translationText;
  const segmentStart = timeline && mode === "playing"
    ? timeline.segments.slice(0, playIndex).reduce((sum, seg) => sum + (seg.duration ?? 0), 0)
    : 0;
  const segmentDuration = timeline?.segments[playIndex]?.duration ?? 0;
  const fadeOut = mode === "playing" && segmentDuration > 0 && segmentStart + segmentDuration - elapsed <= fadeMs / 1000;
  const succeeded = job?.state === "succeeded";
  const renderInProgress = job?.state === "queued" || job?.state === "running";
  const playingAyahNo = mode === "playing" && timeline ? timeline.segments[playIndex]?.ayah : null;

  return (
    <section
      id="preview"
      ref={sectionRef}
      className="qvs-stage-well flex min-h-0 flex-1 flex-col border-b-0"
      aria-label="Video preview"
    >
      <div className={`${succeeded ? "hidden" : "flex"} flex-wrap items-center gap-2 border-b border-line px-3 py-2 lg:px-4`}>
        {mode === "static" ? (
          <div className="flex items-center gap-1" role="group" aria-label="Preview ayah">
            <button
              type="button"
              onClick={() => onPreviewIndexChange(Math.max(0, previewIndex - 1))}
              disabled={previewIndex <= 0}
              aria-label="Previous ayah in selection"
              className="qvs-btn qvs-btn-ghost h-9 w-9 p-0 disabled:opacity-40"
            >
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                <path d="M10 3 5 8l5 5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
            <span className="min-w-14 text-center text-[13px] tabular-nums text-ink">
              {current ? `${current.surah}:${current.ayah}` : "—"}
            </span>
            <button
              type="button"
              onClick={() => onPreviewIndexChange(Math.min(ayahs.length - 1, previewIndex + 1))}
              disabled={previewIndex >= ayahs.length - 1}
              aria-label="Next ayah in selection"
              className="qvs-btn qvs-btn-ghost h-9 w-9 p-0 disabled:opacity-40"
            >
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                <path d="m6 3 5 5-5 5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <span aria-live="off" className="text-[12.5px] tabular-nums text-ink">
              {fmtTime(elapsed)} / {timeline ? fmtTime(timeline.total) : "0:00"}
            </span>
          </div>
        )}
        <span className="hidden text-[11px] text-ink-3 sm:inline">
          {ayahs.length
            ? mode === "playing"
              ? `Playing ${playIndex + 1} of ${ayahs.length} · ${playingAyahNo ? `${selection.surah}:${playingAyahNo}` : ""}`
              : `${previewIndex + 1} of ${ayahs.length} selected ayahs`
            : "No ayahs selected"}
        </span>

        {/* play / stop + safe zones */}
        <div className="ms-auto flex items-center gap-2">
          <button type="button" className="qvs-icon-btn" title={fullscreen ? "Exit fullscreen" : "Fullscreen preview"} aria-label={fullscreen ? "Exit preview fullscreen" : "Fullscreen preview"}
            onClick={() => { if (fullscreen) void document.exitFullscreen?.().catch(() => undefined); else void sectionRef.current?.requestFullscreen?.().catch(() => undefined); }}>⛶</button>
          {mode === "static" ? (
            <button
              type="button"
              onClick={startPlayback}
              disabled={!ayahs.length}
              className="qvs-btn h-9 border border-gold/40 bg-gold/10 px-3 text-[13px] font-semibold text-gold hover:bg-gold/20 disabled:opacity-40"
            >
              <svg width="11" height="12" viewBox="0 0 11 12" fill="currentColor" aria-hidden="true">
                <path d="M0 0.8c0-.6.7-1 1.2-.6l9 5.1c.5.3.5 1 0 1.3l-9 5.1c-.5.3-1.2-.1-1.2-.7V0.8Z" />
              </svg>
              Play preview
            </button>
          ) : (
            <button
              type="button"
              onClick={stopPlayback}
              className="qvs-btn qvs-btn-ghost h-9 px-3 text-[13px] hover:border-danger/60 hover:text-danger"
            >
              <svg width="10" height="10" viewBox="0 0 10 10" fill="currentColor" aria-hidden="true">
                <rect width="10" height="10" rx="1.5" />
              </svg>
              {mode === "preparing" ? "Cancel" : "Stop"}
            </button>
          )}
          <label
            className={`flex items-center gap-1.5 text-[12px] ${zonesForFormat ? "cursor-pointer text-ink-2" : "cursor-not-allowed text-ink-3/50"}`}
            title={zonesForFormat ? undefined : `${preset.label} has no platform UI safe zone — nothing to avoid`}
          >
            <input
              type="checkbox"
              checked={safeZone}
              onChange={toggleSafeZone}
              disabled={!zonesForFormat}
              className="h-3.5 w-3.5 accent-[var(--color-gold)]"
            />
            Safe zones
          </label>
          {safeZone ? (
            <div role="radiogroup" aria-label="Safe zone platform" className="flex overflow-hidden rounded-sm border border-line">
              {(Object.keys(SAFE_ZONES) as SafePlatform[]).map((p) => (
                <button
                  key={p}
                  type="button"
                  role="radio"
                  aria-checked={platform === p}
                  onClick={() => choosePlatform(p)}
                  className={`px-2 py-1 text-[11px] font-medium ${platform === p ? "bg-line-strong text-ink" : "text-ink-2 hover:text-ink"}`}
                >
                  {SAFE_ZONES[p].label}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {renderInProgress && job ? (
        <div className="border-b border-line bg-surface/70 px-3 py-2 lg:px-4" role="status" aria-live="polite">
          <div className="flex items-center justify-between gap-3 text-[12px]">
            <span className="min-w-0 truncate text-ink-2"><strong className="font-semibold text-ink">Rendering · {Math.round(job.progress * 100)}%</strong>{job.stage ? ` · ${job.stage}` : ""}</span>
            {onCancelRender ? <button type="button" className="qvs-btn qvs-btn-ghost h-7 shrink-0 px-2 text-[12px] hover:border-danger/60 hover:text-danger" onClick={onCancelRender}>Cancel render</button> : null}
          </div>
          <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-line" aria-hidden="true">
            <div className="h-full rounded-full bg-gold transition-[width] duration-200" style={{ width: `${Math.min(100, Math.max(0, job.progress * 100))}%` }} />
          </div>
          {job.detail ? <p className="mt-1 truncate text-[11px] text-ink-3">{job.detail}</p> : null}
        </div>
      ) : null}
      {job?.state === "failed" && job.error ? (
        <div className="border-b border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-danger lg:px-4" role="alert">
          Render failed: {job.error}
        </div>
      ) : null}
      {job?.state === "canceled" ? <p className="border-b border-line px-3 py-2 text-[12px] text-ink-2" role="status">Render canceled. You can keep editing.</p> : null}
      {renderConnectionError ? <p className="border-b border-line px-3 py-2 text-[12px] text-gold" role="status">{renderConnectionError}</p> : null}

      {/* playback progress + notices */}
      {mode !== "static" && timeline ? (
        <div className="border-b border-line px-4 py-1.5">
          <div className="h-1 w-full overflow-hidden rounded-full bg-line">
            <div
              className="h-full rounded-full bg-gold"
              style={{ width: `${Math.min(100, (elapsed / (timeline.total || 1)) * 100)}%` }}
            />
          </div>
          {mode === "preparing" ? (
            <p className="mt-1 text-[11px] text-ink-3" aria-live="polite">
              Preparing recitation audio — downloading and measuring each ayah…
            </p>
          ) : null}
          {timeline.estimated && mode === "playing" ? (
            <p className="mt-1 text-[11px] text-ink-3" role="status">
              Estimated pacing (audio unavailable: {playError}). Rendered video will use measured audio timing.
            </p>
          ) : null}
        </div>
      ) : null}

      <div className="qvs-sr-preview" role="region" aria-label="Readable preview content">
        <h2>{surahMeta ? `${surahMeta.englishName}, verse ${current?.ayah ?? ""}` : "Verse preview"}</h2>
        {current ? <p lang="ar" dir="rtl">{current.arabic}</p> : <p>No verse selected.</p>}
        {currentTranslation ? <p lang={inferredTranslationCode ?? undefined} dir={translationDirection ?? "auto"}>{currentTranslation}</p> : null}
      </div>

      {/* stage */}
      <div ref={wrapRef} className="relative min-h-0 flex-1 overflow-hidden p-3 lg:p-5">
        {succeeded && job?.result ? (
          <ResultView job={job} onReset={onReset} surahMeta={surahMeta} ayah={current} translationText={currentTranslation} translationLanguageCode={inferredTranslationCode} translationDirection={translationDirection} />
        ) : (
          <div className="flex h-full items-center justify-center">
            <div
              className="relative overflow-hidden rounded-md border border-line"
              style={{ width: STAGE_W * scale, height: STAGE_H * scale, boxShadow: "var(--shadow-stage)" }}
            >
              <div style={{ transform: `scale(${scale})`, transformOrigin: "top left", width: STAGE_W, height: STAGE_H }}>
                <VersePreview
                  surahMeta={surahMeta}
                  ayah={current}
                  translationText={currentTranslation}
                  text={text}
                  bgEntry={bgEntry}
                  backgrounds={backgrounds}
                  bgSettings={bgSettings}
                  width={STAGE_W}
                  height={STAGE_H}
                  playhead={mode === "playing" ? elapsed : playhead}
                  audioDuration={audioDuration}
                  playing={mode === "playing"}
                  layout={layout}
                  translationLanguageCode={inferredTranslationCode}
                  translationDirection={translationDirection}
                  fadeMs={fadeMs}
                  fadingOut={fadeOut}
                />
              </div>
              {safeZone && zonesForFormat
                ? SAFE_ZONES[platform].boxes.map((z, i) => (
                    <div
                      key={i}
                      aria-hidden="true"
                      className="pointer-events-none absolute border border-dashed border-[#e08060] bg-[#e08060]/8"
                      style={{
                        top: z.top ? `${z.top}%` : undefined,
                        bottom: z.bottom ? `${z.bottom}%` : undefined,
                        insetInlineEnd: z.end ? `${z.end}%` : undefined,
                        insetInlineStart: z.start ? `${z.start}%` : undefined,
                        left: !z.start && !z.end ? 0 : undefined,
                        right: !z.start && !z.end ? 0 : undefined,
                        ...(z.top && !z.bottom ? { height: `${z.top}%`, top: 0 } : {}),
                        ...(z.bottom && !z.top ? { height: `${z.bottom}%`, bottom: 0 } : {}),
                      }}
                    >
                      {z.note ? (
                        <span className="absolute inset-x-0 top-1 text-center text-[10px] font-medium text-[#e08060]">
                          {z.note}
                        </span>
                      ) : null}
                    </div>
                  ))
                : null}
            </div>
          </div>
        )}
      </div>
      {!succeeded ? <div className="flex shrink-0 items-center gap-3 border-t border-line px-4 py-2">
        <output className="w-10 text-[12px] tabular-nums text-ink-2">{fmtTime(playhead)}</output>
        <input type="range" className="qvs-range min-w-0 flex-1" aria-label="Preview position" aria-valuetext={`${fmtTime(playhead)} of ${fmtTime(audioDuration)}`}
          min={0} max={audioDuration || 0} step={0.01} value={Math.min(playhead, audioDuration || 0)} disabled={!audioDuration || mode === "preparing"} onChange={(event) => onSeek(Number(event.target.value))} />
        <span className="text-[12px] tabular-nums text-ink-3">{fmtTime(audioDuration)}</span>
      </div> : null}
    </section>
  );
}

function ResultView({
  job,
  onReset,
  surahMeta,
  ayah,
  translationText,
  translationLanguageCode,
  translationDirection,
}: {
  job: JobSnapshot;
  onReset: () => void;
  surahMeta?: SurahMeta;
  ayah?: Ayah;
  translationText: string | null;
  translationLanguageCode?: string | null;
  translationDirection?: "ltr" | "rtl" | "auto" | null;
}) {
  const r = job.result!;
  const headingRef = useRef<HTMLHeadingElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const inspectRef = useRef<HTMLButtonElement>(null);
  const [frame, setFrame] = useState<ExportFrame | null>(null);
  const [frameError, setFrameError] = useState<string | null>(null);
  const inspectFrame = () => {
    try {
      if (!videoRef.current) return;
      setFrame(captureExportFrame(videoRef.current));
      setFrameError(null);
    } catch (error) {
      setFrameError(error instanceof Error ? error.message : "Could not read this video frame.");
    }
  };
  const closeFrame = () => { setFrame(null); inspectRef.current?.focus(); };
  useEffect(() => { headingRef.current?.focus(); }, [job.id]);
  const warnings = [...(job.warnings ?? []), ...(r.warnings ?? [])];
  return (
    <div className="scroll-thin flex h-full flex-col gap-4 overflow-y-auto">
      <div className="flex items-center gap-2 text-ok" role="status">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <circle cx="8" cy="8" r="7" stroke="currentColor" strokeWidth="1.5" />
          <path d="m5 8.2 2 2L11 6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <h2 ref={headingRef} tabIndex={-1} className="text-[13.5px] font-medium">Video generated successfully</h2>
      </div>
      <div className="qvs-sr-preview" role="region" aria-label="Rendered verse context">
        <p>{surahMeta?.englishName ?? `Surah ${r.surah}`}, ayahs {r.fromAyah} through {r.toAyah}</p>
        {ayah ? <p lang="ar" dir="rtl">{ayah.arabic}</p> : null}
        {translationText ? <p lang={translationLanguageCode ?? undefined} dir={translationDirection ?? "auto"}>{translationText}</p> : null}
      </div>
      <div className="flex flex-wrap items-center justify-center gap-2">
        <a href={api.downloadUrl(job.id)} download={r.filename} className="qvs-btn qvs-btn-primary h-9 px-4">Download MP4</a>
        {r.lightFilename && r.lightUrl ? <a href={r.lightUrl} download={r.lightFilename} className="qvs-btn qvs-btn-ghost px-3">Download Light{r.lightResolution ? ` - ${r.lightResolution}` : ""}{r.lightSizeBytes ? ` - ${(r.lightSizeBytes / 1024 / 1024).toFixed(1)} MB` : ""}</a> : null}
        {r.masterFilename && r.masterUrl ? <a href={r.masterUrl} download={r.masterFilename} className="qvs-btn qvs-btn-ghost px-3">Download Master</a> : null}
        <button type="button" onClick={onReset} className="qvs-btn qvs-btn-ghost px-3">Back to editor</button>
      </div>
      <HighQualityVideo ref={videoRef} key={r.filename} src={r.url} showControls label="Generated video player" className="mx-auto w-full max-w-[min(100%,380px)] shrink-0 rounded-md border border-line" style={{ aspectRatio: r.resolution.replace("x", "/"), maxHeight: "54dvh" }} />
      <div className="flex flex-col items-center gap-1">
        <button ref={inspectRef} type="button" onClick={inspectFrame} className="qvs-btn qvs-btn-ghost h-9 px-3 text-[12px]">Inspect frame quality</button>
        {frameError ? <p role="alert" className="text-[12px] text-danger">{frameError}</p> : null}
      </div>

      {frame ? <ExportFrameInspector frame={frame} onClose={closeFrame} /> : null}
      {warnings.length ? <div className="mx-auto w-full max-w-[520px] rounded-md border border-gold/30 bg-gold/10 px-4 py-3 text-[12px] text-ink-2" role="status"><p className="font-medium text-ink">Render notes</p><ul className="mt-1 list-disc ps-4">{warnings.map((warning, index) => <li key={`${warning}-${index}`}>{warning}</li>)}</ul></div> : null}
      <dl className="mx-auto grid w-full max-w-[520px] grid-cols-2 gap-x-6 gap-y-2 rounded-md border border-line bg-surface px-4 py-3 text-[12.5px] sm:grid-cols-3">
        <Meta label="Duration" value={`${r.duration.toFixed(1)}s`} /><Meta label="Resolution" value={r.resolution} /><Meta label="Size" value={`${(r.sizeBytes / 1024 / 1024).toFixed(1)} MB`} /><Meta label="Codecs" value={`${r.videoCodec} + ${r.audioCodec}`} /><Meta label="Frame rate" value="30 fps" /><Meta label="Ayahs" value={`${r.fromAyah}–${r.toAyah}`} />
      </dl>
      <p className="mx-auto max-w-[520px] break-words pb-3 text-[11px] leading-relaxed text-ink-3">Saved to <code className="text-ink-2">output/{r.filename}</code></p>
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-[11px] text-ink-3">{label}</dt>
      <dd className="tabular-nums text-ink">{value}</dd>
    </div>
  );
}
