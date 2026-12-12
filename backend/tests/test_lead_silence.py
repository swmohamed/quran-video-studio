"""Recitation starts at once: quiet head detection/trim, and the first verse on frame 0."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, ".")

from app.core.ffmpeg import tools  # noqa: E402
from app.renderer import audio as raudio  # noqa: E402
from app.renderer.encode import build_args  # noqa: E402
from app.renderer.timeline import Segment  # noqa: E402

SR = raudio.SR


def _wav(path: Path, quiet_s: float, voice_s: float, room_db: float = -62.0) -> None:
    rng = np.random.default_rng(1)
    room = rng.normal(0, 10 ** (room_db / 20), int(quiet_s * SR))
    t = np.arange(int(voice_s * SR)) / SR
    voice = 0.3 * np.sin(2 * np.pi * 220 * t)
    x = np.concatenate([room, voice]).astype(np.float32)
    raudio._write_wav(np.stack([x, x], axis=1), path)


def test_lead_silence_found_and_cut():
    d = Path(tempfile.mkdtemp())
    src, out = d / "a.wav", d / "b.wav"
    _wav(src, 1.2, 2.0, room_db=-48)  # audible room tone, still far under the voice
    lead = raudio.lead_silence(src)
    assert abs(lead - (1.2 - raudio.LEAD_KEEP_S)) < 0.02, lead
    raudio.trim_head(src, lead, out)
    assert raudio.lead_silence(out) == 0.0
    assert abs(len(raudio._decode(out)) / SR - (3.2 - lead)) < 0.01


def test_short_head_and_cap():
    d = Path(tempfile.mkdtemp())
    _wav(d / "short.wav", 0.1, 1.0)
    assert raudio.lead_silence(d / "short.wav") == 0.0
    _wav(d / "long.wav", 5.0, 1.0)
    assert raudio.lead_silence(d / "long.wav") == raudio.LEAD_MAX_S


def test_first_verse_on_frame_zero():
    """Through the real encoder filter graph: the first ayah card is drawn on the very first frame."""
    d = Path(tempfile.mkdtemp())
    w, h = 108, 192
    Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(d / "persist.png")
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    card.paste((255, 255, 255, 255), (20, 80, 88, 112))
    card.save(d / "card0.png")
    card.save(d / "card1.png")
    _wav(d / "a.wav", 0.0, 2.0)
    segs = [Segment(1, 1, d / "a.wav", 1.0, 0.0, 1.0, d / "card0.png"),
            Segment(1, 2, d / "a.wav", 1.0, 1.0, 2.0, d / "card1.png")]
    bg_args = ["-f", "lavfi", "-i", f"color=c=0x203040:s={w}x{h}:r=30:d=2"]
    out = d / "v.mp4"
    args = build_args("[0:v]format=gbrp[bgv]", bg_args, d / "a.wav", d / "persist.png",
                      segs, 2.0, out, "small")
    args = args[: args.index("-progress")]
    r = subprocess.run([tools.ffmpeg, *args], capture_output=True)
    assert r.returncode == 0, r.stderr.decode()[-800:]
    png = d / "f0.png"
    subprocess.run([tools.ffmpeg, "-v", "error", "-i", str(out), "-frames:v", "1", "-y", str(png)], check=True)
    px = Image.open(png).convert("L").getpixel((54, 96))
    assert px > 200, f"first frame has no verse text (luma {px})"
