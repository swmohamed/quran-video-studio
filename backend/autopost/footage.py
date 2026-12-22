"""Look at a downloaded stock clip before using it: is the picture clean, sharp, dark enough
for white text but not black, and does it open on a picture rather than a fade from black?"""
from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

import numpy as np

from app.core.ffmpeg import tools

log = logging.getLogger("autopost")
HEAD_SECONDS = 3.0
HEAD_FPS = 5
# Words in a clip's title or tags that do not belong behind a recitation.
UNSUITABLE = re.compile(
    r"\b(people|person|persons|man|men|woman|women|girls?|boys?|couples?|crowd(s|ed)?|pedestrians?|models?|"
    r"party|club|nightclub|danc\w*|concert|music|musician|guitar|bar|pub|beer|wine|alcohol|cigarette|smoking|"
    r"casino|neon|traffic|cars?|taxi|bus|driving|drive|race|racing|shopping|restaurant|"
    r"christmas|xmas|santa|halloween|new year|fireworks?|church|cathedral|crucifix|temple|statue|"
    r"horror|zombie|blood|gun|fight\w*|dogs?|pigs?)\b", re.I)


def unsuitable(item: dict) -> bool:
    return bool(UNSUITABLE.search(f"{item.get('name') or ''} {item.get('tags') or ''}".replace("-", " ")))


def _frames(args: list[str], width: int, height: int) -> np.ndarray:
    proc = subprocess.run([tools.ffmpeg, "-v", "error", "-nostdin", *args, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                          capture_output=True, timeout=120)
    n = len(proc.stdout) // (width * height)
    return np.frombuffer(proc.stdout[:n * width * height], np.uint8).reshape(n, height, width).astype(np.float32)


def _cover(width: int, height: int) -> str:
    return f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=area,crop={width}:{height}"


def frame_stats(f: np.ndarray, text_pct: float = 60) -> dict:
    """Numbers for one grey frame (0-255) at output size."""
    # Noise: Immerkaer's operator cancels edges and slopes; the median looks at flat areas.
    lap = (f[:-2, :-2] + f[:-2, 2:] + f[2:, :-2] + f[2:, 2:] + 4 * f[1:-1, 1:-1]
           - 2 * (f[:-2, 1:-1] + f[2:, 1:-1] + f[1:-1, :-2] + f[1:-1, 2:]))
    noise = float(np.median(np.abs(lap))) / (0.6745 * 6)
    # Sharpness: how steep the strongest edges are, after a 2x2 mean so grain does not count.
    s = (f[:-1, :-1] + f[1:, :-1] + f[:-1, 1:] + f[1:, 1:]) / 4
    edge = float(np.percentile(np.abs(np.diff(s, axis=1)), 99.5))
    h = f.shape[0]
    band = f[int(h * max(0, text_pct - 14) / 100):int(h * min(100, text_pct + 14) / 100)]
    return {"luma": float(f.mean()), "noise": noise, "edge": edge, "behindText": float(np.percentile(band, 90))}


def score(m: dict) -> float:
    """Higher is better, about 0 to 1 for a usable clip."""
    out = min(m["edge"] / 25, 1.0) - 0.7 * min(m["noise"] / 5, 1.0)
    if m["luma"] < 22:                    # nearly black: nothing to look at
        out -= min(1.0, (22 - m["luma"]) / 12)
    if m["luma"] > 105:                   # bright daylight: white text gets lost
        out -= min(1.0, (m["luma"] - 105) / 50)
    if m["behindText"] > 150:
        out -= min(0.6, (m["behindText"] - 150) / 120)
    return out


def bright_start(head: list[float], usual: float) -> float:
    """Seconds to skip at the front of a clip that fades in from black (0 if it does not)."""
    if usual <= 0 or not head or head[0] >= 0.75 * usual:
        return 0.0
    for i, v in enumerate(head):
        if v >= 0.75 * usual:
            return round((i + 1) / HEAD_FPS, 2)
    return 0.0


def measure(path: Path, seconds: float, width: int, height: int, text_pct: float = 60) -> dict | None:
    """Averages over the key frames of the part that will be used, or None if unreadable."""
    try:
        keys = _frames(["-skip_frame", "nokey", "-t", f"{max(4.0, seconds):.2f}", "-i", str(path), "-an",
                        "-vf", _cover(width, height), "-fps_mode", "passthrough", "-frames:v", "8"], width, height)
        head = _frames(["-t", f"{HEAD_SECONDS}", "-i", str(path), "-an",
                        "-vf", f"fps={HEAD_FPS},{_cover(64, 36)}"], 64, 36)
    except (subprocess.SubprocessError, OSError) as exc:
        log.info("Could not measure %s: %s", path.name, exc)
        return None
    if not len(keys) or not len(head):
        return None
    lumas = [float(h.mean()) for h in head]
    usual = float(np.median([float(k.mean()) for k in keys] + lumas))
    start = bright_start(lumas, usual)
    stats = [frame_stats(k, text_pct) for k in (keys[1:] if start and len(keys) > 1 else keys)]
    out = {k: round(float(np.mean([s[k] for s in stats])), 2) for k in stats[0]}
    out["start"] = start
    out["score"] = round(score(out), 3)
    return out
