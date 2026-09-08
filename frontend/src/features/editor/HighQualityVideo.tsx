import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type CSSProperties, type VideoHTMLAttributes } from "react";

type Fit = "contain" | "cover";
type PositionY = "top" | "center" | "bottom";

type HighQualityVideoProps = Omit<VideoHTMLAttributes<HTMLVideoElement>, "controls" | "className" | "style"> & {
  /** The canvas surface fills this element; give the element a stable size. */
  className?: string;
  style?: CSSProperties;
  fit?: Fit;
  positionY?: PositionY;
  showControls?: boolean;
  label?: string;
};

/**
 * Displays decoded video through a two-pass canvas scale.
 *
 * Chromium can use a very coarse scaler when a high-resolution <video> is
 * displayed in a small editor/player window. We first copy the decoded frame
 * into a native-size bitmap, then make one high-quality resize into the
 * device-pixel-ratio display canvas. The hidden video remains the timing and
 * audio source, so this changes only presentation quality.
 */
export const HighQualityVideo = forwardRef<HTMLVideoElement, HighQualityVideoProps>(function HighQualityVideo({
  className = "",
  style,
  fit = "contain",
  positionY = "center",
  showControls = false,
  label = "Video player",
  muted,
  onTimeUpdate,
  onLoadedMetadata,
  onLoadedData,
  onLoadStart,
  onPlay,
  onPause,
  onEnded,
  onError,
  ...videoProps
}, forwardedRef) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const nativeRef = useRef<HTMLCanvasElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const nativeContextRef = useRef<CanvasRenderingContext2D | null>(null);
  const outputContextRef = useRef<CanvasRenderingContext2D | null>(null);
  const frameRequestRef = useRef<number | null>(null);
  const rafRef = useRef<number | null>(null);
  const drawRef = useRef<() => void>(() => {});
  const cancelPresentationRef = useRef<() => void>(() => {});
  const renderableRef = useRef(false);
  const failedRef = useRef(false);
  const visibleRef = useRef(true);
  const intersectingRef = useRef(true);
  const sizeRef = useRef({ width: 0, height: 0 });
  const [renderable, setRenderable] = useState(false);
  const [failed, setFailed] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(1);
  const [isMuted, setIsMuted] = useState(Boolean(muted));
  const [isFullscreen, setIsFullscreen] = useState(false);

  useImperativeHandle(forwardedRef, () => videoRef.current!, []);

  const cancelFrame = useCallback(() => {
    const video = videoRef.current as (HTMLVideoElement & { cancelVideoFrameCallback?: (id: number) => void }) | null;
    if (frameRequestRef.current !== null && video?.cancelVideoFrameCallback) video.cancelVideoFrameCallback(frameRequestRef.current);
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    frameRequestRef.current = null;
    rafRef.current = null;
  }, []);

  // Hide the previous bitmap in the same layout pass as a source replacement.
  // Without this, a background clip swap can briefly show the old scene while
  // the new video's first decoded frame is still loading.
  useLayoutEffect(() => {
    cancelFrame();
    cancelPresentationRef.current();
    renderableRef.current = false;
    failedRef.current = false;
    setRenderable(false);
    setFailed(false);
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);
  }, [cancelFrame, videoProps.src]);

  const draw = useCallback(() => {
    const video = videoRef.current;
    const native = nativeRef.current;
    const canvas = canvasRef.current;
    const stage = stageRef.current;
    if (!visibleRef.current || !video || !native || !canvas || !stage || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || !video.videoWidth || !video.videoHeight) return;
    // Context objects and canvas bitmaps are retained for the component's
    // lifetime. This hot path only copies pixels; it does not allocate a
    // canvas, ImageBitmap, or context for every decoded frame.
    const nativeContext = nativeContextRef.current ?? native.getContext("2d", { alpha: false });
    const outputContext = outputContextRef.current ?? canvas.getContext("2d", { alpha: false });
    if (!nativeContext || !outputContext) {
      failedRef.current = true;
      setFailed(true);
      return;
    }
    nativeContextRef.current = nativeContext;
    outputContextRef.current = outputContext;
    if (native.width !== video.videoWidth || native.height !== video.videoHeight) {
      native.width = video.videoWidth;
      native.height = video.videoHeight;
    }
    try {
      nativeContext.drawImage(video, 0, 0, native.width, native.height);
      const targetWidth = sizeRef.current.width;
      const targetHeight = sizeRef.current.height;
      if (!targetWidth || !targetHeight) return;
      if (canvas.width !== targetWidth || canvas.height !== targetHeight) {
        canvas.width = targetWidth;
        canvas.height = targetHeight;
      }
      outputContext.imageSmoothingEnabled = true;
      outputContext.imageSmoothingQuality = "high";
      outputContext.fillStyle = "#000";
      outputContext.fillRect(0, 0, targetWidth, targetHeight);
      const scale = fit === "cover"
        ? Math.max(targetWidth / native.width, targetHeight / native.height)
        : Math.min(targetWidth / native.width, targetHeight / native.height);
      const drawWidth = Math.round(native.width * scale);
      const drawHeight = Math.round(native.height * scale);
      const x = Math.round((targetWidth - drawWidth) / 2);
      const y = positionY === "top" ? 0 : positionY === "bottom" ? targetHeight - drawHeight : Math.round((targetHeight - drawHeight) / 2);
      outputContext.drawImage(native, x, y, drawWidth, drawHeight);
    } catch {
      failedRef.current = true;
      setFailed(true);
      return;
    }
    if (!renderableRef.current) {
      renderableRef.current = true;
      setRenderable(true);
    }
  }, [fit, positionY]);
  drawRef.current = draw;

  const requestNextFrame = useCallback(() => {
    cancelFrame();
    const video = videoRef.current as (HTMLVideoElement & { requestVideoFrameCallback?: (callback: () => void) => number }) | null;
    if (!video || failedRef.current || !visibleRef.current || video.paused || video.ended) return;
    if (video.requestVideoFrameCallback) {
      frameRequestRef.current = video.requestVideoFrameCallback(() => {
        drawRef.current();
        requestNextFrame();
      });
    } else {
      rafRef.current = requestAnimationFrame(() => {
        drawRef.current();
        requestNextFrame();
      });
    }
  }, [cancelFrame]);

  useEffect(() => {
    const video = videoRef.current;
    const stage = stageRef.current;
    if (!video || !stage) return;
    let initialFrame: number | null = null;
    let presentationRaf: number | null = null;
    const cancelPresentation = () => {
      if (initialFrame !== null) video.cancelVideoFrameCallback?.(initialFrame);
      if (presentationRaf !== null) cancelAnimationFrame(presentationRaf);
      initialFrame = presentationRaf = null;
    };
    cancelPresentationRef.current = cancelPresentation;
    const syncSize = () => {
      const dpr = Math.max(1, window.devicePixelRatio || 1);
      // The Quran preview is deliberately scaled down with a CSS transform.
      // clientWidth gives the canvas' border-free containing block while the
      // rect exposes the post-transform size. Combining them precisely matches
      // the visible canvas rather than its one-pixel stage border.
      const bounds = stage.getBoundingClientRect();
      const scaleX = stage.offsetWidth > 0 ? bounds.width / stage.offsetWidth : 1;
      const scaleY = stage.offsetHeight > 0 ? bounds.height / stage.offsetHeight : 1;
      sizeRef.current = {
        width: Math.max(1, Math.round(stage.clientWidth * scaleX * dpr)),
        height: Math.max(1, Math.round(stage.clientHeight * scaleY * dpr)),
      };
    };
    const refresh = () => { syncSize(); drawRef.current(); };
    const refreshPresentedFrame = () => {
      cancelPresentation();
      refresh();
      // loadeddata can precede Chromium's first drawable GPU surface. A
      // paused player then has no playback callback to replace the black
      // bitmap. Observe presentation independently of the playback loop.
      if (video.requestVideoFrameCallback) initialFrame = video.requestVideoFrameCallback(() => { initialFrame = null; refresh(); });
      // A cached paused frame may already have been presented before the
      // listener attached; redraw after paint also covers that case.
      presentationRaf = requestAnimationFrame(() => {
        presentationRaf = requestAnimationFrame(() => { presentationRaf = null; refresh(); });
      });
    };
    const resetSurface = () => {
      cancelFrame();
      cancelPresentation();
      renderableRef.current = false;
      failedRef.current = false;
      setRenderable(false);
      setFailed(false);
      setPlaying(false);
      setCurrentTime(0);
      setDuration(0);
    };
    const handlePlay = () => { setPlaying(true); refresh(); requestNextFrame(); };
    const handlePause = () => { setPlaying(false); cancelFrame(); refresh(); };
    const handleLoaded = () => {
      setDuration(Number.isFinite(video.duration) ? video.duration : 0);
      setCurrentTime(video.currentTime || 0);
      setVolume(video.volume);
      setIsMuted(video.muted);
      refreshPresentedFrame();
    };
    const handleTime = () => setCurrentTime(video.currentTime || 0);
    const handleVolume = () => { setVolume(video.volume); setIsMuted(video.muted); };
    const handleError = () => { failedRef.current = true; setFailed(true); };
    const handleVisibility = () => {
      visibleRef.current = intersectingRef.current && document.visibilityState === "visible";
      if (visibleRef.current) {
        refresh();
        requestNextFrame();
      } else cancelFrame();
    };
    const observer = new ResizeObserver(refresh);
    observer.observe(stage);
    // Preview scale changes live on an ancestor. Observe ancestor layout and
    // style changes so a paused frame is also redrawn at the right density.
    const mutationObserver = new MutationObserver(refresh);
    for (let ancestor = stage.parentElement; ancestor; ancestor = ancestor.parentElement) {
      observer.observe(ancestor);
      mutationObserver.observe(ancestor, { attributes: true, attributeFilter: ["class", "style"] });
    }
    const intersectionObserver = "IntersectionObserver" in window
      ? new IntersectionObserver(([entry]) => {
        intersectingRef.current = entry.isIntersecting;
        visibleRef.current = entry.isIntersecting && document.visibilityState === "visible";
        if (visibleRef.current) {
          refresh();
          requestNextFrame();
        } else cancelFrame();
      })
      : null;
    intersectionObserver?.observe(stage);
    video.addEventListener("loadedmetadata", handleLoaded);
    video.addEventListener("loadeddata", handleLoaded);
    video.addEventListener("loadstart", resetSurface);
    video.addEventListener("emptied", resetSurface);
    video.addEventListener("seeked", refresh);
    video.addEventListener("canplay", refreshPresentedFrame);
    video.addEventListener("pause", handlePause);
    video.addEventListener("play", handlePlay);
    video.addEventListener("ended", handlePause);
    video.addEventListener("timeupdate", handleTime);
    video.addEventListener("volumechange", handleVolume);
    video.addEventListener("error", handleError);
    window.addEventListener("resize", refresh);
    document.addEventListener("visibilitychange", handleVisibility);
    refresh();
    return () => {
      observer.disconnect();
      mutationObserver.disconnect();
      intersectionObserver?.disconnect();
      cancelFrame();
      cancelPresentation();
      video.removeEventListener("loadedmetadata", handleLoaded);
      video.removeEventListener("loadeddata", handleLoaded);
      video.removeEventListener("loadstart", resetSurface);
      video.removeEventListener("emptied", resetSurface);
      video.removeEventListener("seeked", refresh);
      video.removeEventListener("canplay", refreshPresentedFrame);
      video.removeEventListener("pause", handlePause);
      video.removeEventListener("play", handlePlay);
      video.removeEventListener("ended", handlePause);
      video.removeEventListener("timeupdate", handleTime);
      video.removeEventListener("volumechange", handleVolume);
      video.removeEventListener("error", handleError);
      window.removeEventListener("resize", refresh);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [cancelFrame, requestNextFrame]);

  // A paused video has no frame callback. Repaint immediately when framing
  // props change instead of waiting for the next seek or playback tick.
  useEffect(() => { draw(); }, [draw]);

  useEffect(() => {
    const stage = stageRef.current;
    const video = videoRef.current as (HTMLVideoElement & { webkitDisplayingFullscreen?: boolean }) | null;
    const syncFullscreen = () => setIsFullscreen(Boolean(
      document.fullscreenElement === stage
      || (document as Document & { webkitFullscreenElement?: Element | null }).webkitFullscreenElement === stage
      || video?.webkitDisplayingFullscreen,
    ));
    document.addEventListener("fullscreenchange", syncFullscreen);
    document.addEventListener("webkitfullscreenchange", syncFullscreen as EventListener);
    video?.addEventListener("webkitbeginfullscreen", syncFullscreen as EventListener);
    video?.addEventListener("webkitendfullscreen", syncFullscreen as EventListener);
    syncFullscreen();
    return () => {
      document.removeEventListener("fullscreenchange", syncFullscreen);
      document.removeEventListener("webkitfullscreenchange", syncFullscreen as EventListener);
      video?.removeEventListener("webkitbeginfullscreen", syncFullscreen as EventListener);
      video?.removeEventListener("webkitendfullscreen", syncFullscreen as EventListener);
    };
  }, []);

  const togglePlayback = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) void video.play().catch(() => { failedRef.current = true; setFailed(true); });
    else video.pause();
  };
  const seek = (value: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = value;
    setCurrentTime(value);
    draw();
  };
  const setPlayerVolume = (value: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.volume = value;
    video.muted = value === 0;
  };
  const toggleMute = () => {
    const video = videoRef.current;
    if (!video) return;
    video.muted = !video.muted;
  };
  const requestFullscreen = () => {
    const stage = stageRef.current;
    const video = videoRef.current as (HTMLVideoElement & { webkitEnterFullscreen?: () => void }) | null;
    if (!stage) return;
    if (document.fullscreenElement === stage) {
      void document.exitFullscreen?.().catch(() => undefined);
      return;
    }
    if (stage.requestFullscreen) {
      void stage.requestFullscreen().catch(() => undefined);
      return;
    }
    // iOS Safari has only the native-video fullscreen API. Its OS player owns
    // the control chrome while active, then returns to these controls on exit.
    if (video?.webkitEnterFullscreen) {
      video.controls = true;
      video.webkitEnterFullscreen();
    }
  };
  const timeLabel = (value: number) => `${Math.floor(value / 60)}:${Math.floor(value % 60).toString().padStart(2, "0")}`;
  const nativeObjectPosition = positionY === "top" ? "center top" : positionY === "bottom" ? "center bottom" : "center";

  return (
    <div ref={stageRef} className={`relative overflow-hidden bg-black ${className}`} style={style} aria-label={label}>
      <canvas ref={canvasRef} className={`absolute inset-0 h-full w-full ${renderable && !failed ? "" : "hidden"}`} style={{ imageRendering: "auto" }} aria-hidden="true" />
      <canvas ref={nativeRef} className="hidden" aria-hidden="true" />
      <video
        ref={videoRef}
        {...videoProps}
        muted={muted}
        playsInline={videoProps.playsInline ?? true}
        controls={failed && showControls}
        className={renderable && !failed ? "absolute h-px w-px opacity-0 pointer-events-none" : `block h-full w-full ${fit === "cover" ? "object-cover" : "object-contain"}`}
        style={renderable && !failed ? undefined : { objectPosition: nativeObjectPosition }}
        onTimeUpdate={(event) => { setCurrentTime(event.currentTarget.currentTime || 0); onTimeUpdate?.(event); }}
        onLoadedMetadata={(event) => { setDuration(Number.isFinite(event.currentTarget.duration) ? event.currentTarget.duration : 0); onLoadedMetadata?.(event); }}
        onLoadedData={(event) => { draw(); onLoadedData?.(event); }}
        onLoadStart={(event) => { onLoadStart?.(event); }}
        onPlay={(event) => { setPlaying(true); requestNextFrame(); onPlay?.(event); }}
        onPause={(event) => { setPlaying(false); cancelFrame(); draw(); onPause?.(event); }}
        onEnded={(event) => { setPlaying(false); cancelFrame(); onEnded?.(event); }}
        onError={(event) => { failedRef.current = true; setFailed(true); onError?.(event); }}
      />
      {showControls && !failed ? <div className="absolute inset-x-0 bottom-0 flex items-center gap-1 border-t border-white/15 bg-black/72 px-1.5 py-1.5 text-ink backdrop-blur-sm sm:gap-2 sm:px-2">
        <button type="button" className="qvs-btn qvs-btn-ghost h-8 min-w-8 px-2" onClick={togglePlayback} aria-label={playing ? "Pause video" : "Play video"}>
          {playing ? <svg aria-hidden="true" viewBox="0 0 16 16" className="mx-auto h-4 w-4 fill-current"><rect x="3" y="2.5" width="3" height="11" rx=".5" /><rect x="10" y="2.5" width="3" height="11" rx=".5" /></svg> : <svg aria-hidden="true" viewBox="0 0 16 16" className="mx-auto h-4 w-4 fill-current"><path d="m4 2.7 9 5.3-9 5.3V2.7Z" /></svg>}
        </button>
        <span className="shrink-0 text-[11px] tabular-nums text-ink-2">{timeLabel(currentTime)}</span>
        <input type="range" min={0} max={duration || 0} step={0.01} value={Math.min(currentTime, duration || 0)} onChange={(event) => seek(Number(event.target.value))} className="min-w-0 flex-1" aria-label="Video position" aria-valuetext={`${timeLabel(currentTime)} of ${timeLabel(duration)}`} />
        <span className="hidden shrink-0 text-[11px] tabular-nums text-ink-2 sm:inline">{timeLabel(duration)}</span>
        <button type="button" className="qvs-btn qvs-btn-ghost h-8 min-w-8 px-2" onClick={toggleMute} aria-label={isMuted ? "Unmute video" : "Mute video"}>
          <svg aria-hidden="true" viewBox="0 0 16 16" className="mx-auto h-4 w-4 fill-none stroke-current" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="M2 6.2h2.6L8 3.6v8.8L4.6 9.8H2z" />{isMuted ? <path d="m10.6 6.2 3 3m0-3-3 3" /> : <><path d="M10.4 5.4a3.8 3.8 0 0 1 0 5.2" /><path d="M12.5 3.5a6.4 6.4 0 0 1 0 9" /></>}</svg>
        </button>
        <input type="range" min={0} max={1} step={0.05} value={isMuted ? 0 : volume} onChange={(event) => setPlayerVolume(Number(event.target.value))} className="hidden w-16 sm:block" aria-label="Volume" />
        <button type="button" className="qvs-btn qvs-btn-ghost h-8 min-w-8 px-2" onClick={requestFullscreen} aria-label={isFullscreen ? "Exit fullscreen" : "Fullscreen video"}><svg aria-hidden="true" viewBox="0 0 16 16" className="mx-auto h-4 w-4 fill-none stroke-current" strokeWidth="1.5"><path d={isFullscreen ? "m6 2.5-3.5 3.5M10 2.5l3.5 3.5M13.5 10 10 13.5M2.5 10 6 13.5" : "M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10"} /></svg></button>
      </div> : null}
      {failed ? <p className="absolute inset-x-3 top-3 rounded-sm border border-danger/50 bg-canvas/90 px-3 py-2 text-[12px] text-danger" role="alert">This video could not be displayed at high quality. The native player is shown when available.</p> : null}
    </div>
  );
});
