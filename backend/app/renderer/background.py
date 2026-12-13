"""Background FFmpeg input + filter construction (cover-crop, adjustments, loop/trim)."""
from __future__ import annotations

from pathlib import Path

from app.core.config import VIDEO_FPS
from app.models.schemas import BackgroundSettings
from app.services.backgrounds import resolve_background

VIDEO_EXT = {".mp4", ".webm", ".mkv", ".mov", ".m4v", ".avi"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}


def background_input_args(bg_path: Path, total_duration: float) -> list[str]:
    """Input flags. Videos loop with -stream_loop; images loop with -loop.

    Classify by image suffix so lossless intermediates (.mkv) and other
    video containers are never opened with the image2 -loop option.
    """
    if bg_path.suffix.lower() in IMAGE_EXT:
        return ["-loop", "1", "-framerate", "30", "-t", f"{total_duration + 1:.3f}", "-i", str(bg_path)]
    return ["-stream_loop", "-1", "-i", str(bg_path)]


def background_filter(
    bg: BackgroundSettings,
    width: int,
    height: int,
    in_label: str = "0:v",
    blur_scale: float = 1.0,
) -> str:
    """Filter chain that mirrors the browser preview EXACTLY:
    cover-scale -> crop -> brightness+contrast in RGB (CSS semantics) ->
    saturation -> gaussian blur -> dark overlay.
    Stays full-chroma RGB so verse overlays are not composited on 4:2:0."""
    chain: list[str] = []

    # cover (high-quality scaling: no chroma smearing on downscale)
    chain.append(
        f"scale={width}:{height}:force_original_aspect_ratio=increase:"
        "flags=lanczos+accurate_rnd+full_chroma_int"
    )
    # crop with vertical position bias, HORIZONTALLY CENTERED — matches the
    # preview's object-cover (object-position: center X)
    if bg.position == "top":
        y = 0
    elif bg.position == "bottom":
        y = "ih-oh"
    else:
        y = "(ih-oh)/2"
    chain.append(f"crop={width}:{height}:(iw-ow)/2:{y}")

    # brightness + contrast in linear RGB — identical math to CSS
    # brightness(x) then contrast(c): v' = (v*x - 128)*c + 128
    chain.append("format=gbrp")
    b = bg.brightness / 100.0
    c = bg.contrast / 100.0
    lut = ":".join(
        f"{ch}='clip((val*{b:.4f}-128)*{c:.4f}+128,0,255)'" for ch in ("r", "g", "b")
    )
    chain.append(f"lutrgb={lut}")

    # CSS saturate() is a luminance-preserving RGB matrix.  FFmpeg's hue=s
    # only accepts YUV, which silently inserted an RGB↔YUV round-trip here
    # and used a different saturation model.  Keep the complete adjustment
    # pipeline in full-chroma RGB and use the CSS Filter Effects matrix.
    sat = bg.saturation / 100.0
    if abs(sat - 1.0) > 0.001:
        chain.append(
            "colorchannelmixer="
            f"rr={0.213 + 0.787 * sat:.6f}:"
            f"rg={0.715 - 0.715 * sat:.6f}:"
            f"rb={0.072 - 0.072 * sat:.6f}:"
            f"gr={0.213 - 0.213 * sat:.6f}:"
            f"gg={0.715 + 0.285 * sat:.6f}:"
            f"gb={0.072 - 0.072 * sat:.6f}:"
            f"br={0.213 - 0.213 * sat:.6f}:"
            f"bg={0.715 - 0.715 * sat:.6f}:"
            f"bb={0.072 + 0.928 * sat:.6f}"
        )

    # Denoise before any blur or sharpen: flat, noise-free areas survive a
    # platform re-encode without breaking into blocks, and sharpening noise
    # would only make it worse.
    if bg.denoise > 0:
        d = float(bg.denoise)
        chain.append(f"hqdn3d={d:.2f}:{d * 0.75:.2f}:{d * 1.5:.2f}:{d * 1.1:.2f}")

    if bg.blur > 0:
        r = max(1, min(40, bg.blur))
        # Both CSS blur(<length>) and FFmpeg gblur's sigma are the Gaussian
        # standard deviation in pixels. The setting is authored in the
        # platform's base-canvas pixels, so scale it with the output tier.
        sigma = r * max(0.01, float(blur_scale))
        chain.append(f"gblur=sigma={sigma:.2f}")

    # Contrast-adaptive sharpening restores edge detail lost in scaling
    # without the halos of an unsharp mask.
    if bg.sharpen > 0:
        chain.append(f"cas=strength={min(100, bg.sharpen) / 100.0:.2f}")

    # Preview applies this as a separate layer after the image filters.
    # Drawing in RGB blends toward true black without shifting chroma.
    if bg.darkOverlay > 0:
        chain.append(
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@{bg.darkOverlay / 100.0:.2f}:t=fill"
        )

    # Normalize source anamorphic pixels before composition.  Without this,
    # a non-square source SAR could leak into the final MP4 even though its
    # pixel dimensions were correct.
    chain.append("setsar=1")
    # Frame-rate only, once, on the background — never after text overlays.
    chain.append(f"fps={VIDEO_FPS}")

    return f"[{in_label}]{','.join(chain)}[bgv]"


def resolve(bg_id: str) -> Path:
    return resolve_background(bg_id)
