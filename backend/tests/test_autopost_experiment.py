"""Unit tests: A/B test variants take turns, are recorded, and are compared in the stats.
Run: python -m pytest tests/test_autopost_experiment.py"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, ".")

from autopost import run, stats  # noqa: E402

EXP = {"id": "background-1", "variants": [{"name": "stock"}, {"name": "black", "background": "night"}]}


def test_variants_take_turns_and_skips_do_not_count():
    state = {"history": []}
    cfg = {"experiment": EXP}
    names = []
    for status in ("PUBLISHED", "PUBLISHED", "SKIPPED", "PUBLISHED"):
        v = run.pick_variant(state, cfg)
        names.append(v["name"])
        state["history"].append({"experiment": v["experiment"], "variant": v["name"], "status": status})
    # the skipped "stock" post doesn't count, so stock comes again after it
    assert names == ["stock", "black", "stock", "stock"]
    assert run.pick_variant(state, cfg)["name"] == "black"
    assert run.pick_variant(state, cfg)["background"] == "night"


def test_no_experiment_means_no_variant():
    assert run.pick_variant({"history": []}, {"experiment": None}) is None
    assert run.pick_variant({"history": []}, {"experiment": {"id": "x", "variants": []}}) is None


def test_variant_config_overrides_only_its_videos():
    cfg = {"platform": "tiktok", "translation": "en-sahih", "style": {"blur": 2, "arabicSize": 76}}
    assert run.variant_config(cfg, None) is cfg
    assert run.variant_config(cfg, {"name": "current"}) is cfg
    out = run.variant_config(cfg, {"name": "night", "config": {"platform": "tiktok-landscape",
                                                               "style": {"arabicSize": 96}}})
    assert out["platform"] == "tiktok-landscape" and out["translation"] == "en-sahih"
    assert out["style"] == {"blur": 2, "arabicSize": 96}
    assert cfg["platform"] == "tiktok" and cfg["style"]["arabicSize"] == 76  # the usual settings untouched


def test_pick_night_prefers_unused_big_wide_long_enough():
    items = [
        {"provider": "pexels", "id": "1", "width": 1080, "height": 1920, "duration": 60},  # tall
        {"provider": "pexels", "id": "2", "width": 1280, "height": 720, "duration": 60},   # too small
        {"provider": "pexels", "id": "3", "width": 1920, "height": 1080, "duration": 12},  # too short
        {"provider": "pexels", "id": "4", "width": 3840, "height": 2160, "duration": 40},
        {"provider": "pexels", "id": "5", "width": 1920, "height": 1080, "duration": 90},
    ]
    assert run._pick_night(items, 30, [1920, 1080], set())["id"] == "4"
    assert run._pick_night(items, 30, [1920, 1080], {"pexels:4"})["id"] == "5"
    assert run._pick_night(items, 30, [1920, 1080], {"pexels:4", "pexels:5"})["id"] == "3"
    # nothing big enough: any wide clip rather than none
    assert run._pick_night(items[:2], 30, [1920, 1080], set())["id"] == "2"
    assert run._pick_night(items[:1], 30, [1920, 1080], set()) is None


def test_night_background_falls_back_when_nothing_found(monkeypatch):
    monkeypatch.setattr(run.stocksvc, "search", lambda *a, **k: [])
    assert run.night_background(30, {**run.DEFAULTS}, []) is None
    assert run.night_background(30, {**run.DEFAULTS, "nightQueries": []}, []) is None


def test_night_caption_and_plain_names(monkeypatch):
    assert run.plain("الفُرۡقَانِ") == "الفرقان"
    assert run.plain("ياسر الدوسري").replace(" ", "_") == "ياسر_الدوسري"
    import json
    cfg = json.loads(Path("../.github/autopost.json").read_text(encoding="utf-8"))
    night = run.variant_config({**run.DEFAULTS, **cfg, "style": {**run.DEFAULTS["style"], **cfg["style"]}},
                               next(v for v in cfg["experiment"]["variants"] if v["name"] == "night"))
    names = {"surahAr": "الفُرۡقَانِ", "surahEn": "Al-Furqaan", "reciter": "Yasser", "reciterAr": "ياسر الدوسري",
             "surahPlain": "الفرقان", "reciterTag": "ياسر_الدوسري"}
    monkeypatch.setattr(run, "opening", lambda *a, **k: "وَكَانَ ٱللَّهُ غَفُورٗا رَّحِيمٗا")
    cap = run.build_caption(night, names, 25, 70, 70)
    assert cap == ("﴿ وَكَانَ اللَّهُ غَفُورٗا رَّحِيمٗا ﴾[ الفرقان: 70]\n"
                   "#قران #ياسر_الدوسري #quran_alkarim #قران_كريم #islamic_video")
    assert "[ الفرقان: 70-72]" in run.build_caption(night, names, 25, 70, 72)
    assert night["platform"] == "tiktok-landscape" and night["translation"] == "none" and night["introFadeMs"] == 1500 and night["introBlackMs"] == 1000


def test_text_style_placement():
    st = {**run.DEFAULTS["style"], "header": False, "textPositionPct": 80, "arabicSize": 96}
    ts = run.text_style({"style": st})
    assert ts.header.show is False and ts.card.positionPct == 80 and ts.arabic.size == 96
    ts = run.text_style({"style": run.DEFAULTS["style"]})
    assert ts.header.show is True and ts.card.positionPct == 52


def test_intro_fade_opens_on_black():
    from app.renderer.encode import build_filter_complex
    assert "fade=t=in" not in build_filter_complex("[0:v]null[bgv]", [], 0.2)
    graph = build_filter_complex("[0:v]null[bgv]", [], 0.2, intro_fade=1.0)
    assert "[base]fade=t=in:st=0.000:d=1.000[intro]" in graph and "[intro]scale=" in graph


def test_stats_tag_and_compare():
    cairo = ZoneInfo("Africa/Cairo")
    t0 = datetime(2026, 12, 14, 6, 7, tzinfo=cairo).timestamp()
    videos = [
        {"id": "1", "create_time": t0, "view_count": 100, "like_count": 30},
        {"id": "2", "create_time": t0 + 13 * 3600, "view_count": 300, "like_count": 60},
        {"id": "3", "create_time": t0 + 16 * 3600, "view_count": 120, "like_count": 30},
        {"id": "4", "create_time": t0 + 60 * 3600, "view_count": 50, "like_count": 5},   # too young
        {"id": "9", "create_time": t0 - 86400, "view_count": 500},                       # before the test
    ]
    posts = [
        # matched by the link
        {"experiment": "background-1", "variant": "stock", "url": "https://www.tiktok.com/@x/video/1", "at": ""},
        # matched by time (Cairo local, a few minutes after TikTok's create_time)
        {"experiment": "background-1", "variant": "black", "url": "",
         "at": datetime.fromtimestamp(t0 + 13 * 3600 + 400, cairo).replace(tzinfo=None).isoformat()},
        {"experiment": "background-1", "variant": "stock", "url": "",
         "at": datetime.fromtimestamp(t0 + 16 * 3600 + 300, cairo).replace(tzinfo=None).isoformat()},
        {"experiment": "background-1", "variant": "black", "url": "",
         "at": datetime.fromtimestamp(t0 + 60 * 3600 + 200, cairo).replace(tzinfo=None).isoformat()},
    ]
    stats.tag_variants(videos, posts)
    assert [v.get("variant") for v in videos] == ["stock", "black", "stock", "black", None]
    res = stats.compare(videos, t0 + 70 * 3600)["background-1"]
    assert res["stock"] == {"videos": 2, "mature": 2, "medianViews": 110.0, "meanViews": 110.0,
                            "likesPer100Views": 27.3}
    assert res["black"]["videos"] == 2 and res["black"]["mature"] == 1 and res["black"]["medianViews"] == 300


def test_stats_reads_state_history():
    tmp = Path(tempfile.mkdtemp())
    stats.STATE_FILE = tmp / "autopost_state.json"
    assert stats._posts() == []
    stats.STATE_FILE.write_text(json.dumps({"history": [
        {"experiment": "e", "variant": "a", "status": "PUBLISHED"},
        {"experiment": "e", "variant": "b", "status": "SKIPPED"},
        {"status": "PUBLISHED"}]}))
    assert [p["variant"] for p in stats._posts()] == ["a"]


def test_caption_text_drops_signs_tiktok_cannot_show():
    # The low meem after tanween showed as empty boxes in a TikTok caption.
    assert run.caption_text("إِنَّ يَوْمَ ٱلْفَصْلِ كَانَ مِيقَٰتًۭا") == "إِنَّ يَوْمَ الْفَصْلِ كَانَ مِيقَٰتًا"
    assert run.caption_text("هُوَ جُندٌۭ لَّكُمْ ۚ يَنصُرُكُم") == "هُوَ جُندٌ لَّكُمْ يَنصُرُكُم"


def test_single_variant_every_post_and_tagged():
    cfg = {"experiment": {"id": "look-1", "variants": [{"name": "night", "background": "night"}]}}
    state = {"history": [{"experiment": "look-1", "variant": "current"},
                         {"experiment": "look-1", "variant": "night"}]}
    for _ in range(3):
        v = run.pick_variant(state, cfg)
        assert v["name"] == "night" and v["background"] == "night" and v["experiment"] == "look-1"
        state["history"].append({"experiment": "look-1", "variant": v["name"]})


def test_live_config_posts_night_only():
    import json
    from pathlib import Path
    cfg = json.loads((Path(__file__).resolve().parents[2] / ".github" / "autopost.json").read_text(encoding="utf-8"))
    names = [v["name"] for v in cfg["experiment"]["variants"]]
    assert names == ["night"]


def test_intro_holds_black_before_fade():
    from app.renderer.encode import build_filter_complex
    graph = build_filter_complex("[0:v]null[bgv]", [], 0.2, intro_fade=1.5, intro_black=1.0)
    assert "fade=t=in:st=1.000:d=1.500[intro]" in graph
