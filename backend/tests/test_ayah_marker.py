"""Ayah-end ornament: no black blot, and no overlap with the verse."""
import numpy as np
from PIL import Image

from app.renderer import text as rtext


def _draw(number: int, size: float = 120.0, outline: bool = True) -> Image.Image:
    _fs, slot_w, _gap = rtext._marker_slot(None, number, size / rtext.MARKER_FALLBACK)
    img = Image.new("RGBA", (int(slot_w) + 200, int(size) + 200), (0, 0, 0, 0))
    rtext.draw_ayah_marker(img, (100, 60, int(slot_w), int(size)), number, "#ffffff",
                           rtext.MARKER_FONT, outline=outline, baseline=int(size) + 60,
                           font_size=size)
    return img


def test_outlined_marker_is_not_filled_dark():
    img = _draw(63)
    a = np.asarray(img)
    ink = a[..., 3] > 40
    dark = (a[..., 3] > 180) & (a[..., :3].max(axis=-1) < 80)
    assert ink.any(), "marker drew nothing"
    assert dark.sum() / ink.sum() < 0.05


def test_fallback_slot_fits_ornament():
    for n in (7, 63, 286):
        size = 120.0
        _fs, slot_w, _gap = rtext._marker_slot(None, n, size / rtext.MARKER_FALLBACK)
        img = _draw(n, size, outline=False)
        x0, _y0, x1, _y1 = img.getchannel("A").getbbox()
        assert x0 >= 100 - 1 and x1 <= 100 + int(slot_w) + 1
