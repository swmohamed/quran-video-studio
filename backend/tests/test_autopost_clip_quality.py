"""Autopost picks only vertical clips big enough for 1080x1920, and softens the footage a little."""
import pytest

from app.services import ayah_visuals as av
from autopost import run


def _item(i, w, h, query="sea waves"):
    return {"provider": "pexels", "id": f"v{i}", "kind": "video", "width": w, "height": h,
            "orientation": av.stocksvc.classify_orientation(w, h), "tags": query, "name": query,
            "duration": 30, "url": f"https://x/{i}.mp4"}


@pytest.fixture
def stock(monkeypatch):
    """Fake stock search: results per query, set by each test."""
    results: dict = {}
    monkeypatch.setattr(av.stocksvc, "provider_available", lambda p: p == "pexels")
    monkeypatch.setattr(av.stocksvc, "search",
                        lambda provider, query, *a, **k: list(results.get(query, results.get("*", []))))
    av.reset_visual_history()
    return results


CONCEPT = av.VisualConcept(category="sea", theme="sea", query="sea waves", reason="r",
                           keywords=("sea", "waves"), strength=1, family="water")


def test_fits_strict_rules():
    size = (1080, 1920)
    assert av._fits_strict(_item(1, 1080, 1920), "portrait", size)
    assert av._fits_strict(_item(2, 2160, 3840), "portrait", size)
    assert not av._fits_strict(_item(3, 3840, 2160), "portrait", size)   # wide: would be cropped
    assert not av._fits_strict(_item(4, 720, 1280), "portrait", size)    # vertical but small
    assert not av._fits_strict({"width": None, "height": None}, "portrait", size)


def test_normal_mode_can_pick_a_wide_clip(stock):
    # A wide 4K clip ranks above a vertical one when relevance ties on resolution.
    stock["*"] = [_item(1, 3840, 2160), _item(2, 1080, 1920)]
    hit = av._search_concept(CONCEPT, "portrait", 10.0, set(), [])
    assert hit is not None


def test_strict_mode_skips_wide_and_small_clips(stock):
    stock["*"] = [_item(1, 3840, 2160), _item(2, 720, 1280), _item(3, 1080, 1920)]
    with av.strict_size(1080, 1920):
        hit = av._search_concept(CONCEPT, "portrait", 10.0, set(), [])
    assert hit["id"] == "v3"


def test_strict_mode_tries_other_queries_before_a_wide_clip(stock):
    stock["sea waves"] = [_item(1, 3840, 2160)]
    stock["*"] = [_item(9, 1080, 1920, "ocean")]
    with av.strict_size(1080, 1920):
        hit = av._fill_concept(CONCEPT, "portrait", 10.0, set(), [], [])
    assert hit["id"] == "v9"


def test_strict_mode_falls_back_when_nothing_fits(stock):
    # Only wide clips anywhere: the ayah still gets footage instead of none.
    stock["*"] = [_item(1, 3840, 2160)]
    with av.strict_size(1080, 1920):
        hit = av._fill_concept(CONCEPT, "portrait", 10.0, set(), [], [])
    assert hit["id"] == "v1"
    assert av._STRICT_MIN.get() is None  # switch is reset after the block


def _cfg(**over):
    cfg = {**run.DEFAULTS, "style": dict(run.DEFAULTS["style"]), **over}
    return cfg


def test_build_background_uses_strict_and_blur(monkeypatch):
    seen = {}

    def fake_suggest(*a, **k):
        seen["strict"] = av._STRICT_MIN.get()
        return {"slots": [{"ayah": 1, "theme": "sea", "item": {
            "provider": "pexels", "id": "7", "url": "u", "width": 1080, "height": 1920}}]}

    monkeypatch.setattr(run.ayah_visuals, "suggest_visuals", fake_suggest)
    monkeypatch.setattr(run.stocksvc, "download", lambda *a, **k: {"id": "src7", "duration": 20})
    monkeypatch.setattr(run, "_fallback_id", lambda wanted: "night-sky")
    bg, keys, _ = run.build_background(1, 1, 1, [(1, 5.0)], _cfg(), [])
    assert seen["strict"] == (1080, 1920)
    assert bg.blur == 0 and bg.denoise == 6 and bg.sharpen == 15
    assert keys == ["pexels:7"]


def test_build_background_both_off(monkeypatch):
    seen = {}

    def fake_suggest(*a, **k):
        seen["strict"] = av._STRICT_MIN.get()
        return {"slots": []}

    monkeypatch.setattr(run.ayah_visuals, "suggest_visuals", fake_suggest)
    monkeypatch.setattr(run, "_fallback_id", lambda wanted: "night-sky")
    cfg = _cfg(minClipSize=[])
    cfg["style"]["blur"] = 0
    bg, _, _ = run.build_background(1, 1, 1, [(1, 5.0)], cfg, [])
    assert seen["strict"] is None
    assert bg.blur == 0


def test_denoise_and_sharpen_in_background_filter():
    from app.models.schemas import BackgroundSettings
    from app.renderer.background import background_filter
    f = background_filter(BackgroundSettings(denoise=3, sharpen=40, blur=0, darkOverlay=18), 1080, 1920)
    assert "hqdn3d=3.00:2.25:4.50:3.30" in f and "cas=strength=0.40" in f and "gblur" not in f
    assert f.index("hqdn3d") < f.index("cas") < f.index("drawbox")
    assert "hqdn3d" not in background_filter(BackgroundSettings(), 1080, 1920)


def test_social_tier_caps_bitrate():
    from app.renderer import encode
    assert encode.QUALITY_TIERS["social"]["maxrate"] == "15M"
