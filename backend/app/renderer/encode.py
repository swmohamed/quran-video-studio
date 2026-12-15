"""Single-pass continuous composition.

Timeline model (professional-editor equivalent):
  [0] background  — ONE continuous input (looped/trimmed to total)
  [1] audio       — ONE continuous WAV (zero-gap assembled recitation)
  [2] persistent  — ONE static overlay (Surah header + card), never fades
  [3+i] ayah text — transparent TEXT-ONLY overlays, 120ms alpha fades

There are no per-ayah scenes, no per-ayah encodes, no background restarts,
no black frames, and no whole-composition fades. Only the verse text
cross-fades at audio boundaries.
"""
from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from typing import Callable

from app.core.config import VIDEO_FPS
from app.core.ffmpeg import FFmpegNotFound, tools
from app.renderer.timeline import Segment

DEFAULT_TEXT_FADE = 0.28

# x264 quality tiers. ``social`` gives upload services a clean, efficient
# source with enough headroom for their own encode; its two-second maximum
# GOP is also a predictable ingest/seek boundary for TikTok, Reels and Shorts.
QUALITY_TIERS = {
    # Deliberately distinct delivery targets: archival-looking, social upload,
    # balanced local playback, and compact sharing.
    "max": {"crf": 14, "preset": "slow", "audio_bitrate": "256k"},
    "social": {
        "crf": 16,
        "preset": "slow",
        "audio_bitrate": "256k",
        "gop": VIDEO_FPS * 2,
        "keyint_min": VIDEO_FPS,
        # x264 slow defaults to five references, which raises a 1080x1920
        # stream to H.264 level 5.0 solely because of decoded-picture-buffer
        # use. Four retains slow-preset efficiency while producing broadly
        # compatible level 4.0 FHD social uploads.
        "refs": 4,
        # TikTok asks for 10-15 Mbps at 1080p30. CRF 16 on busy footage can go
        # far past that, which buys nothing once the app re-encodes it.
        "maxrate": "15M",
        "bufsize": "30M",
    },
    "high": {"crf": 18, "preset": "medium", "audio_bitrate": "192k"},
    "small": {"crf": 24, "preset": "fast", "audio_bitrate": "128k"},
}


class EncodeError(RuntimeError):
    pass


def _overlay_prep(extra: str, overlay_scale: tuple[int, int] | None) -> str:
    """Keep the PNG as lossless RGBA; Lanczos-downscale at most once.

    Scaling straight-alpha RGBA directly blends the RGB in transparent pixels
    into the visible edge.  Our transparent canvas is black, so that path
    creates a dark fringe and thins the antialiased Quran strokes.  Scale in
    premultiplied-alpha space, then restore straight alpha for ``overlay``.
    """
    steps = ["format=rgba"]
    if overlay_scale:
        steps.extend(
            (
                "premultiply=inplace=1",
                f"scale={overlay_scale[0]}:{overlay_scale[1]}:"
                "flags=lanczos+accurate_rnd+full_chroma_int",
                "unpremultiply=inplace=1",
            )
        )
    if extra:
        steps.append(extra)
    return ",".join(steps)


def build_filter_complex(
    bg_filter: str,
    segments: list[Segment],
    fade: float,
    overlay_scale: tuple[int, int] | None = None,
    output_format: str = "yuv420p",
    intro_fade: float = 0.0,
    intro_black: float = 0.0,
) -> str:
    """overlay_scale: when text layers were rendered supersampled,
    they are lanczos-downscaled here once. Composition stays full-chroma
    (gbrp) until a single final yuv420p convert for H.264."""
    parts = [bg_filter]
    # persistent header+card layer: static, always on, never faded
    parts.append(f"[2:v]{_overlay_prep('', overlay_scale)}[persist]")
    parts.append(
        "[bgv][persist]overlay=x=0:y=0:shortest=0:format=gbrp:alpha=straight[base]"
    )
    prev = "base"
    for i, seg in enumerate(segments):
        idx = 3 + i  # 0=bg, 1=audio, 2=persistent, 3..=ayah text
        start, end = seg.start, seg.end
        tf = min(max(0.0, fade), max(0.04, (end - start) / 4))
        fade_out_st = max(start, end - tf)
        if i == 0:
            # First ayah: text is fully present from frame 0 — no fade-in,
            # so the very first frame already carries the verse.
            extra = (
                f"setpts=PTS-STARTPTS+{start:.3f}/TB,"
                f"fade=t=out:st={fade_out_st:.3f}:d={tf:.3f}:alpha=1"
            )
        else:
            extra = (
                f"setpts=PTS-STARTPTS+{start:.3f}/TB,"
                f"fade=t=in:st={start:.3f}:d={tf:.3f}:alpha=1,"
                f"fade=t=out:st={fade_out_st:.3f}:d={tf:.3f}:alpha=1"
            )
        parts.append(f"[{idx}:v]{_overlay_prep(extra, overlay_scale)}[ov{i}]")
        parts.append(
            f"[{prev}][ov{i}]overlay=x=0:y=0:eof_action=pass:shortest=0:"
            f"format=gbrp:alpha=straight[v{i}]"
        )
        prev = f"v{i}"
    if intro_fade > 0 or intro_black > 0:
        # Open on black, hold it for intro_black seconds, then fade the whole
        # picture (footage and verse) in. fade=in shows black before st.
        d = max(intro_fade, 0.04)
        parts.append(f"[{prev}]fade=t=in:st={intro_black:.3f}:d={d:.3f}[intro]")
        prev = "intro"
    # One chroma downsample, after every overlay — never before text.
    # Explicit full-RGB → limited bt709 so cream verse ink is not crushed
    # by an implicit range guess.
    parts.append(
        f"[{prev}]scale=in_range=full:out_range=tv:out_color_matrix=bt709:"
        f"flags=accurate_rnd+full_chroma_int,"
        f"setparams=color_primaries=bt709:color_trc=bt709:"
        f"colorspace=bt709:range=tv,format={output_format}[vout]"
    )
    parts.append("[1:a]aformat=sample_rates=44100:channel_layouts=stereo[aout]")
    return ";".join(parts)


def build_args(
    bg_filter: str,
    bg_args: list[str],
    audio_path: Path,
    persistent_png: Path,
    segments: list[Segment],
    total: float,
    out_path: Path,
    quality: str = "high",
    overlay_scale: tuple[int, int] | None = None,
    fade: float = DEFAULT_TEXT_FADE,
    intro_fade: float = 0.0,
    intro_black: float = 0.0,
) -> list[str]:
    filter_complex = build_filter_complex(bg_filter, segments, fade, overlay_scale, intro_fade=intro_fade,
                                         intro_black=intro_black)
    tier = QUALITY_TIERS.get(quality, QUALITY_TIERS["high"])
    gop_args: list[str] = []
    if "gop" in tier:
        gop_args = [
            "-g", str(tier["gop"]),
            "-keyint_min", str(tier["keyint_min"]),
            "-refs", str(tier["refs"]),
        ]
    if "maxrate" in tier:
        gop_args += ["-maxrate", tier["maxrate"], "-bufsize", tier["bufsize"]]
    args = [
        "-y", "-hide_banner", "-nostdin",
        *bg_args,
        "-i", str(audio_path),
        "-loop", "1", "-framerate", str(VIDEO_FPS), "-t", f"{total:.3f}", "-i", str(persistent_png),
    ]
    for seg in segments:
        seg_dur = seg.end - seg.start + 0.05
        args += ["-loop", "1", "-framerate", str(VIDEO_FPS), "-t", f"{seg_dur:.3f}",
                 "-i", str(seg.card_path)]
    args += [
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", tier["preset"], "-crf", str(tier["crf"]),
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(VIDEO_FPS),
        *gop_args,
        "-x264-params", "aq-mode=3:deblock=-1,-1",
        "-sws_flags", "lanczos+accurate_rnd+full_chroma_int",
        # explicit color pipeline — prevents player-side washed/shifted colors
        "-color_range", "tv", "-colorspace", "bt709",
        "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-b:a", tier["audio_bitrate"], "-ar", "44100", "-ac", "2",
        # Stock footage often carries GPS/camera/title metadata.  Do not copy
        # private or misleading source metadata into the creator's export.
        "-map_metadata", "-1", "-map_chapters", "-1",
        "-movflags", "+faststart",
        "-t", f"{total:.3f}",
        str(out_path),
        "-progress", "pipe:1", "-nostats",
    ]
    return args


def run_encode(
    bg_filter: str,
    bg_args: list[str],
    audio_path: Path,
    persistent_png: Path,
    segments: list[Segment],
    total: float,
    out_path: Path,
    on_progress: Callable[[float], None],
    register_proc: Callable[[subprocess.Popen], None],
    quality: str = "high",
    overlay_scale: tuple[int, int] | None = None,
    fade: float = DEFAULT_TEXT_FADE,
    timeout: float | None = None,
    intro_fade: float = 0.0,
    intro_black: float = 0.0,
) -> None:
    args = build_args(bg_filter, bg_args, audio_path, persistent_png, segments, total, out_path, quality,
                      overlay_scale, fade, intro_fade=intro_fade, intro_black=intro_black)
    try:
        ffmpeg = tools.ffmpeg
    except FFmpegNotFound as exc:
        raise EncodeError(str(exc)) from exc

    proc = subprocess.Popen(
        [ffmpeg, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
    )
    register_proc(proc)

    stderr_tail: list[str] = []
    timed_out = threading.Event()
    watchdog_seconds = timeout or max(300.0, total * 12.0)

    def watchdog() -> None:
        if not timed_out.wait(watchdog_seconds) and proc.poll() is None:
            timed_out.set()
            proc.kill()

    threading.Thread(target=watchdog, daemon=True).start()

    def drain_stderr() -> None:
        try:
            for line in proc.stderr:
                stderr_tail.append(line)
                if len(stderr_tail) > 60:
                    del stderr_tail[:30]
        except Exception:
            pass

    threading.Thread(target=drain_stderr, daemon=True).start()

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if line.startswith(("out_time_us=", "out_time_ms=")):
            try:
                val = int(line.split("=", 1)[1])
                out_time = val / 1_000_000.0
                on_progress(min(1.0, max(0.0, out_time / total)) if total > 0 else 0.0)
            except ValueError:
                continue
        elif line.startswith("progress="):
            if line.split("=", 1)[1] == "end":
                break

    proc.wait()
    if timed_out.is_set():
        out_path.unlink(missing_ok=True)
        raise EncodeError("FFmpeg encoding timed out.")
    timed_out.set()  # disarm watchdog
    on_progress(1.0)
    if proc.returncode != 0:
        out_path.unlink(missing_ok=True)
        tail = "\n".join(stderr_tail[-12:]).strip()
        raise EncodeError(
            f"FFmpeg encoding failed (exit code {proc.returncode})."
            + (f"\n{tail}" if tail else "")
        )


def build_prores_args(
    bg_filter: str,
    bg_args: list[str],
    audio_path: Path,
    persistent_png: Path,
    segments: list[Segment],
    total: float,
    out_path: Path,
    fade: float,
    profile: str = "prores_hq",
    overlay_scale: tuple[int, int] | None = None,
) -> list[str]:
    """Direct-from-composition archival encode; never transcodes delivery H.264."""
    args = build_args(bg_filter, bg_args, audio_path, persistent_png, segments, total,
                      out_path, "max", overlay_scale, fade)
    filter_i = args.index("-filter_complex") + 1
    prores_fmt = "yuva444p10le" if profile == "prores_4444" else "yuv422p10le"
    args[filter_i] = build_filter_complex(bg_filter, segments, fade, overlay_scale, prores_fmt)
    video_i = args.index("-c:v")
    args[video_i:video_i + 10] = [
        "-c:v", "prores_ks", "-profile:v", "4" if profile == "prores_4444" else "3",
        "-pix_fmt", "yuva444p10le" if profile == "prores_4444" else "yuv422p10le",
    ]
    if "-x264-params" in args:
        x264_i = args.index("-x264-params")
        del args[x264_i:x264_i + 2]
    audio_i = args.index("-c:a")
    # Replace AAC bitrate/rate/channel options with uncompressed 24-bit PCM at 48 kHz.
    args[audio_i:audio_i + 8] = ["-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2"]
    return args


def run_prores_encode(*args, register_proc: Callable[[subprocess.Popen], None],
                       on_progress: Callable[[float], None], **kwargs) -> None:
    total = float(args[5])
    out_path = args[6]
    command = build_prores_args(*args, **kwargs)
    try:
        proc = subprocess.Popen([tools.ffmpeg, *command], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    except FFmpegNotFound as exc:
        raise EncodeError(str(exc)) from exc
    register_proc(proc)
    stderr: list[str] = []
    timed_out = threading.Event()
    def watchdog() -> None:
        if not timed_out.wait(max(600.0, total * 15.0)) and proc.poll() is None:
            timed_out.set()
            proc.kill()
    threading.Thread(target=watchdog, daemon=True).start()
    def drain() -> None:
        assert proc.stderr is not None
        stderr.extend(proc.stderr)
    threading.Thread(target=drain, daemon=True).start()
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.startswith(("out_time_us=", "out_time_ms=")):
            try:
                on_progress(min(1.0, int(line.split("=", 1)[1]) / 1_000_000.0 / total))
            except ValueError:
                pass
    proc.wait()
    if timed_out.is_set():
        Path(out_path).unlink(missing_ok=True)
        raise EncodeError("ProRes encoding timed out.")
    timed_out.set()
    if proc.returncode != 0:
        Path(out_path).unlink(missing_ok=True)
        raise EncodeError("ProRes encoding failed.\n" + "".join(stderr[-12:]))
    on_progress(1.0)
