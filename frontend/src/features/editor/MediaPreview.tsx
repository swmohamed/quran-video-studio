import { useEffect, useId, useRef, useState } from "react";

/** Asset inspection never changes the selected background or its timeline. */
export function MediaPreview({ thumb, src, kind, label, roomy = false }: {
  thumb?: string | null; src?: string | null; kind: "image" | "video"; label: string; roomy?: boolean;
}) {
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [visible, setVisible] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);
  const [requested, setRequested] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    setPosterFailed(false); setRequested(false); setPlaying(false); setReady(false); setError(false);
  }, [src, thumb]);
  useEffect(() => {
    const node = root.current;
    if (!node) return;
    const observer = new IntersectionObserver(([entry]) => {
      setVisible(entry.isIntersecting);
      if (!entry.isIntersecting) video.current?.pause();
    }, { rootMargin: "100px" });
    observer.observe(node);
    const pauseOther = (event: Event) => { if ((event as CustomEvent<string>).detail !== id) video.current?.pause(); };
    const hide = () => { if (document.hidden) video.current?.pause(); };
    window.addEventListener("qvs-asset-play", pauseOther);
    document.addEventListener("visibilitychange", hide);
    return () => { observer.disconnect(); window.removeEventListener("qvs-asset-play", pauseOther); document.removeEventListener("visibilitychange", hide); };
  }, [id]);
  useEffect(() => {
    if (requested && visible && video.current) void video.current.play().catch((error: unknown) => {
      setRequested(false);
      // Scrolling away or choosing another preview can interrupt play().
      // That is an intentional pause, not a failed media source.
      if (error instanceof DOMException && error.name === "AbortError") return;
      setError(true);
    });
  }, [requested, visible]);
  const useVideo = kind === "video" && src && (requested || ready || (!thumb || posterFailed) && visible);
  return <div ref={root} className="qvs-media-preview">
    <div className={`relative flex items-center justify-center overflow-hidden bg-canvas ${roomy ? "h-60" : "aspect-[4/3]"}`}>
      {thumb && !posterFailed && !ready ? <img src={thumb} alt={label} loading="lazy" onError={() => setPosterFailed(true)} className="h-full w-full object-contain" /> : null}
      {kind === "image" && (!thumb || posterFailed) && src ? error ? <span className="text-[12px] text-ink-3">Image preview unavailable</span> : <img src={src} alt={label} loading="lazy" className="h-full w-full object-contain" onError={() => setError(true)} /> : null}
      {useVideo ? <video ref={video} src={src} muted playsInline loop preload="metadata" aria-label={`${label} video preview`}
        className={`absolute inset-0 h-full w-full object-contain ${ready ? "" : "opacity-0"}`}
        onLoadedMetadata={(event) => { if (!requested) event.currentTarget.currentTime = Math.min(1, (event.currentTarget.duration || 1) / 4); }}
        onLoadedData={() => setReady(true)} onSeeked={() => setReady(true)} onError={() => { setError(true); setRequested(false); }}
        onPlay={() => { setPlaying(true); window.dispatchEvent(new CustomEvent("qvs-asset-play", { detail: id })); }}
        onPause={() => { setPlaying(false); setRequested(false); }} /> : null}
      {!ready && (!thumb || posterFailed) && kind === "video" && src ? <span className="px-4 text-center text-[12px] text-ink-3">{error ? "Preview unavailable" : "Loading video thumbnail…"}</span> : null}
      {!src && !thumb ? <span className="text-[12px] text-ink-3">No matching video</span> : null}
    </div>
    {kind === "video" && src ? <button type="button" className="flex min-h-9 w-full items-center justify-center gap-2 border-y border-line bg-surface-2 text-[12px] font-medium text-ink-2 hover:text-gold"
      aria-label={`${playing ? "Pause" : "Preview"} ${label}`} onClick={() => {
        if (playing) video.current?.pause();
        else { setError(false); setRequested(true); }
      }}><span aria-hidden="true">{playing ? "Ⅱ" : "▷"}</span>{playing ? "Pause preview" : error ? "Retry preview" : "Preview video"}</button> : null}
  </div>;
}
