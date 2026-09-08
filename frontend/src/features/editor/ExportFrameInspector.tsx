import { useEffect, useRef, useState } from "react";

export type ExportFrame = { pixels: HTMLCanvasElement; time: number };

/** Decode at native size first. Scaling a video directly into even a
 * high-quality canvas can use the same coarse video scaler as <video>. */
export function captureExportFrame(video: HTMLVideoElement): ExportFrame {
  if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
    throw new Error("The video is still loading. Try inspecting again in a moment.");
  }
  video.pause();
  const pixels = document.createElement("canvas");
  pixels.width = video.videoWidth;
  pixels.height = video.videoHeight;
  const context = pixels.getContext("2d");
  if (!context) throw new Error("Frame inspection is unavailable in this browser.");
  context.drawImage(video, 0, 0);
  return { pixels, time: video.currentTime };
}

export function ExportFrameInspector({ frame, onClose }: { frame: ExportFrame; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [native, setNative] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current!;
    if (!dialog.open) dialog.showModal();
    // Removing the dialog on unmount also removes it from the top layer.
    // Closing in effect cleanup would dismiss it during StrictMode's replay.
  }, []);

  useEffect(() => {
    const stage = stageRef.current!;
    const canvas = canvasRef.current!;
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const source = frame.pixels;
      // Size the backing store in physical pixels. CSS must not resample it
      // again. 100% maps each source pixel to one physical display pixel.
      const scale = native ? 1 : Math.min(1,
        stage.clientWidth * dpr / source.width,
        stage.clientHeight * dpr / source.height);
      canvas.width = Math.max(1, Math.floor(source.width * scale));
      canvas.height = Math.max(1, Math.floor(source.height * scale));
      canvas.style.width = `${canvas.width / dpr}px`;
      canvas.style.height = `${canvas.height / dpr}px`;
      const context = canvas.getContext("2d");
      if (!context) return;
      context.imageSmoothingEnabled = true;
      context.imageSmoothingQuality = "high";
      context.drawImage(source, 0, 0, canvas.width, canvas.height);
    };
    const observer = new ResizeObserver(draw);
    observer.observe(stage);
    window.addEventListener("resize", draw);
    draw();
    return () => { observer.disconnect(); window.removeEventListener("resize", draw); };
  }, [frame, native]);

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="export-frame-title"
      className="m-auto w-[min(1100px,calc(100%-24px))] max-w-none rounded-md border border-line bg-canvas p-0 text-ink shadow-xl backdrop:bg-black/75">
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <h2 id="export-frame-title" className="text-[14px] font-semibold">Inspect exported frame</h2>
        <span className="text-[12px] tabular-nums text-ink-3">{frame.pixels.width} × {frame.pixels.height} · {frame.time.toFixed(2)}s</span>
        <button type="button" autoFocus onClick={() => dialogRef.current?.close()} className="qvs-btn qvs-btn-ghost ms-auto h-9 px-3">Close</button>
      </div>
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <div className="flex gap-1" role="group" aria-label="Frame zoom">
          <button type="button" aria-pressed={!native} onClick={() => setNative(false)} className={`qvs-btn h-9 px-3 ${!native ? "qvs-btn-primary" : "qvs-btn-ghost"}`}>Fit</button>
          <button type="button" aria-pressed={native} onClick={() => setNative(true)} className={`qvs-btn h-9 px-3 ${native ? "qvs-btn-primary" : "qvs-btn-ghost"}`}>100%</button>
        </div>
        <p className="text-[12px] text-ink-2">{native ? "One video pixel per display pixel. Scroll to inspect details." : "High-quality resize of the decoded MP4 frame."}</p>
      </div>
      <div ref={stageRef} className="scroll-thin h-[min(64dvh,760px)] overflow-auto bg-black">
        <canvas ref={canvasRef} className="mx-auto block max-w-none" role="img" aria-label={`Decoded export frame at ${frame.time.toFixed(2)} seconds`} />
      </div>
      <p className="px-4 py-3 text-[12px] leading-relaxed text-ink-2">Small media-player windows can lose fine detail while resizing. This view shows pixels from your MP4; it does not sharpen or change the file.</p>
    </dialog>
  );
}
