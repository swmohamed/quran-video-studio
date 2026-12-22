"""The "words" look: no black start, clips compared by eye before one is used, a searchable caption,
and a cover that shows the verse."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app.core.ffmpeg import tools
from app.services import quran as qsvc
from autopost import footage, run, zernio

LIVE = json.loads((Path(__file__).resolve().parents[2] / ".github" / "autopost.json").read_text(encoding="utf-8"))


VARIANTS = {v["name"]: v for v in LIVE["experiment"]["variants"]}


def _base():
    return {**run.DEFAULTS, **LIVE, "style": {**run.DEFAULTS["style"], **LIVE["style"]}}


def _live_cfg(name="words"):
    return run.variant_config(_base(), VARIANTS[name])


def _names(surah, reciter="ياسر الدوسري"):
    plain = run.plain(qsvc.get_surah(surah)["arabicName"])
    return {"surahAr": qsvc.get_surah(surah)["arabicName"], "surahEn": "", "reciter": "", "reciterAr": reciter,
            "surahPlain": plain, "reciterTag": reciter.replace(" ", "_"), "surahTag": "سورة_" + plain.replace(" ", "_")}


@pytest.mark.parametrize("name", ["words", "words-tall"])
def test_live_looks_show_picture_and_verse_from_the_first_frame(name):
    cfg = _live_cfg(name)
    assert LIVE["experiment"]["id"] == "look-2" and list(VARIANTS) == ["words-tall", "words"]
    assert cfg["introBlackMs"] == 0 and cfg["introFadeMs"] == 0
    assert cfg["phraseText"] is True and cfg["translation"] == "none" and cfg["clipCandidates"] == 3
    ts = run.text_style(cfg)
    assert ts.arabic.weight == 500 and ts.glow and not ts.header.show
    assert ts.arabic.size == {"words": 215, "words-tall": 124}[name]


def test_live_looks_differ_only_in_shape_and_text_placement():
    a, b = (json.loads(json.dumps(VARIANTS[n]["config"])) for n in ("words-tall", "words"))
    assert (a.pop("platform"), b.pop("platform")) == ("tiktok", "tiktok-landscape")
    assert (a.pop("minClipSize"), b.pop("minClipSize")) == ([1080, 1920], [1920, 1080])
    for style in (a["style"], b["style"]):
        for k in ("textPositionPct", "arabicSize", "textWidthPct"):
            style.pop(k, None)
    assert a == b


def test_posts_alternate_over_every_time_slot_and_pairs_share_a_search():
    state, seen = {"history": []}, []
    for _ in range(12):
        v = run.pick_variant(state, LIVE)
        seen.append((v["name"], v["turn"]))
        state["history"].append({"experiment": "look-2", "variant": v["name"] + "-whole", "status": "PUBLISHED"})
    assert [n for n, _ in seen] == ["words-tall", "words"] * 6
    assert [t for _, t in seen] == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]
    assert {n for n, _ in seen[0::3]} == {n for n, _ in seen[1::3]} == set(VARIANTS)  # 3 posts a day


def test_tall_text_keeps_clear_of_tiktoks_buttons_and_caption():
    """Every phrase of every passage: inside the middle 80 % of the width, above the caption."""
    from app.renderer import phrases, text as rtext
    ts = run.text_style(_live_cfg("words-tall"))
    words, longest = set(), {}
    for p in json.loads((run.DATA_DIR / "passages.json").read_text(encoding="utf-8"))["passages"]:
        for a in qsvc._verses_file(p["surah"])["ayahs"]:
            if p["from"] <= a["ayah"] <= p["to"]:
                for ph in phrases.split(a["arabic"]):
                    longest[ph.text] = {**a, "arabic": ph.text, "endsAyah": True}
                    words.update(ph.text.split())
    recs = sorted(longest.values(), key=lambda r: -len(r["arabic"]))[:12]
    recs += [{**recs[0], "arabic": w} for w in sorted(words, key=len)[-12:]]
    lay = rtext.compute_layout(2, recs, lambda a: None, ts, 1080, 1920, 1.0, wide=True)
    assert lay.ar_size == 124                                   # nothing had to shrink
    ts.glow = False                                             # measure the letters, not their shadow
    for rec in recs:
        x0, y0, x1, y1 = rtext.render_ayah_overlay(rec, None, ts, lay, 1080, 1920, 1.0).getbbox()
        assert x0 >= 108 and x1 <= 972 and y0 >= 200 and y1 <= 1400, (rec["arabic"], (x0, y0, x1, y1))


def test_live_caption_keeps_the_title_out_of_the_verse_brackets():
    cap = run.build_caption(_live_cfg(), _names(25), 25, 67, 67, "عباد الرحمن", [], 0)
    lines = cap.split("\n")
    verse = run.caption_text(run.opening(25, 67, 67, 10))
    assert lines[0] == f"\u200f﴿ {verse} ﴾\u200f"
    assert lines[1] == "عباد الرحمن | سورة الفرقان 67"
    assert lines[2] == "بصوت القارئ ياسر الدوسري"
    assert lines[4].split() == ["#سورة_الفرقان", "#ياسر_الدوسري", "#القران_الكريم", "#قران_كريم", "#quran"]


def test_title_stays_outside_brackets_in_any_template():
    cfg = {**run.DEFAULTS, "caption": "﴿ {opening} ﴾\n#x"}
    cap = run.build_caption(cfg, _names(3), 3, 190, 190, "إن في خلق السماوات والأرض")
    assert cap.split("\n")[1:] == ["إن في خلق السماوات والأرض", "#x"]


def test_about_line_does_not_say_the_surah_twice():
    cfg = {**run.DEFAULTS, "caption": "{about}"}
    assert run.build_caption(cfg, _names(1), 1, 1, 7, "الفاتحة") == "سورة الفاتحة 1-7"


def test_surah_names_as_people_type_them():
    names = [run.plain(qsvc.get_surah(i)["arabicName"]) for i in range(1, 115)]
    assert [names[i - 1] for i in (1, 3, 5, 34, 78)] == ["الفاتحة", "آل عمران", "المائدة", "سبأ", "النبأ"]
    assert not any(ch in "ٱـ" for n in names for ch in n)


def test_opening_never_stops_inside_la_ilaha():
    words = run.opening(3, 18, 18, 5).split()
    assert words[-1] == "…" and words[-2] not in ("لَآ", "إِلَٰهَ", "إِلَّا")


def _item(i, w, h, dur=30, name="snow night"):
    return {"provider": "pexels", "id": str(i), "width": w, "height": h, "duration": dur, "name": name, "url": "u"}


def test_rank_puts_clean_4k_first_and_unsuitable_last():
    items = [_item(1, 1920, 1080), _item(2, 3840, 2160, name="Christmas lights at night"), _item(3, 3840, 2160),
             _item(4, 3840, 2160, name="woman walking in snow")]
    assert [i["id"] for i in run._rank_night(items, 25, [1920, 1080], set())] == ["3", "1", "2", "4"]
    tall = [_item(5, 1080, 1920), _item(6, 2160, 3840), _item(7, 3840, 2160)]
    assert [i["id"] for i in run._rank_night(tall, 25, [1920, 1080], set(), tall=True)] == ["6", "5"]


def test_unsuitable_matches_whole_words():
    assert footage.unsuitable({"name": "Neon City", "tags": ""}) and footage.unsuitable({"tags": "snow, man, road"})
    assert not footage.unsuitable({"name": "Snowy mountain", "tags": "romance, landscape, barn, woods"})


def test_best_clip_is_chosen_by_its_picture(monkeypatch):
    looks = {"a": {"score": 0.2, "start": 0}, "b": None, "c": {"score": 0.7, "start": 1.4}}
    monkeypatch.setattr(run.stocksvc, "search", lambda p, *a, **k: [_item(i, 3840, 2160) for i in ("a", "b", "x", "c")])

    def download(provider, id_, *a, **k):
        if id_ == "x":
            raise RuntimeError("404")
        return {"id": id_, "duration": 30}

    monkeypatch.setattr(run.stocksvc, "download", download)
    monkeypatch.setattr(run, "resolve_background", lambda i: i)
    monkeypatch.setattr(run.footage, "measure", lambda path, *a: looks[path])
    monkeypatch.setattr(run, "_fallback_id", lambda w: "night-sky")
    cfg = {**_live_cfg(), "clipCandidates": 4}
    bg, keys, _ = run.night_background(20.0, cfg, [])
    assert keys == ["pexels:c"]
    assert bg.clips[0].trimStart == 1.4 and bg.clips[0].trimEnd == 21.9
    assert bg.denoise == 3                                   # 4K source: half the clean-up
    bg, _, _ = run.night_background(29.5, cfg, [])
    assert bg.clips[0].trimStart == 0.5                      # never shorter than the recitation


def _clip(path: Path, vf: str, src="gradients=s=1920x1080:c0=0x101820:c1=0x506080:n=2:d=5:speed=0.01"):
    subprocess.run([tools.ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", src, "-vf", vf, "-t", "5", "-r", "30",
                    "-g", "15", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p",
                    str(path)], check=True)
    return path


GRID = "drawgrid=w=240:h=180:t=6:c=0x9098a0"


@pytest.fixture(scope="module")
def looks(tmp_path_factory):
    d = tmp_path_factory.mktemp("clips")
    clips = {"clean": GRID, "soft": f"{GRID},gblur=sigma=9", "grain": f"{GRID},noise=alls=40:allf=t",
             "black": f"{GRID},eq=brightness=-0.27", "fades": f"{GRID},fade=t=in:d=1.5"}
    return {k: footage.measure(_clip(d / f"{k}.mp4", vf), 5, 1920, 1080) for k, vf in clips.items()}


def _search_only(monkeypatch, found, looks=None):
    monkeypatch.setattr(run.stocksvc, "search", lambda p, q, *a, **k: list(found.get(q, [])))
    monkeypatch.setattr(run.stocksvc, "download", lambda p, id_, *a, **k: {"id": id_, "duration": 30})
    monkeypatch.setattr(run, "resolve_background", lambda i: i)
    monkeypatch.setattr(run.footage, "measure", lambda path, *a: {"score": (looks or {}).get(path, 0.5), "start": 0})
    monkeypatch.setattr(run, "_fallback_id", lambda w: "night-sky")


def test_tall_look_takes_only_big_vertical_clips(monkeypatch):
    cfg = {**_live_cfg("words-tall"), "nightQueries": ["a", "b"], "nightTurn": 0}
    wide, small = _item(1, 3840, 2160), _item(2, 720, 1280)
    _search_only(monkeypatch, {"a": [wide, small], "b": [_item(3, 2160, 3840)]})
    assert run.night_background(20, cfg, [])[1] == ["pexels:3"]
    _search_only(monkeypatch, {"a": [wide, small], "b": [_item(4, 2160, 3840, name="party people")]})
    assert run.night_background(20, cfg, []) is None


def test_a_bad_picture_is_passed_over(monkeypatch):
    found = {"a": [_item(1, 3840, 2160)], "b": [_item(2, 3840, 2160)]}
    cfg = {**_live_cfg(), "nightQueries": ["a", "b"], "nightTurn": 0}
    _search_only(monkeypatch, found, {"1": -0.4})
    assert run.night_background(20, cfg, [])[1] == ["pexels:2"]
    _search_only(monkeypatch, found, {"1": -0.4, "2": -0.6})     # both bad: the better one, not no post
    assert run.night_background(20, cfg, [])[1] == ["pexels:1"]
    tall = {**_live_cfg("words-tall"), "nightQueries": ["a"], "nightTurn": 0}
    _search_only(monkeypatch, {"a": [_item(5, 2160, 3840)]}, {"5": -0.4})
    assert run.night_background(20, tall, []) is None             # vertical falls back to the wide look


def test_measure_prefers_the_sharp_clean_clip(looks):
    for other in ("soft", "grain", "black"):
        assert looks["clean"]["score"] > looks[other]["score"] + 0.1, (other, looks)
    assert looks["grain"]["noise"] > 3 * looks["clean"]["noise"]


def test_measure_skips_a_fade_from_black(looks):
    assert looks["clean"]["start"] == 0
    assert 0.8 <= looks["fades"]["start"] <= 1.8


def test_unreadable_clip_is_not_measured(tmp_path):
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"nope")
    assert footage.measure(bad, 5, 1920, 1080) is None


def test_bright_start_rules():
    assert footage.bright_start([40.0] * 15, 40) == 0
    assert footage.bright_start([0.0, 10.0, 32.0, 40.0], 40) == 0.6
    assert footage.bright_start([0.0] * 15, 0) == 0
    assert isinstance(footage.frame_stats(np.zeros((108, 192), np.float32))["luma"], float)


def test_cover_moment_is_sent_to_zernio(monkeypatch, tmp_path):
    sent = {}
    monkeypatch.setattr(zernio, "tiktok_account", lambda u: {"_id": "a"})
    monkeypatch.setattr(zernio, "upload", lambda p: "https://m/v.mp4")
    monkeypatch.setattr(zernio, "_call", lambda m, p, b=None, params=None: sent.update(b) or (201, {"post": {"_id": "1"}}))
    zernio.post_video(tmp_path / "v.mp4", "c", {"coverMs": 900})
    assert sent["tiktokSettings"]["video_cover_timestamp_ms"] == 900
    zernio.post_video(tmp_path / "v.mp4", "c", {"coverMs": None})
    assert "video_cover_timestamp_ms" not in sent["tiktokSettings"]


def _make(monkeypatch, done=2, night=None, history=()):
    monkeypatch.setattr(run, "reciter_for_today", lambda c: {"id": "dosari", "name": "Y", "arabicName": "ياسر الدوسري"})
    monkeypatch.setattr(run, "next_passage", lambda *a: ({"id": "p", "to": 68, "title": "عباد الرحمن"},
                                                         (25, 67, 68, [(67, 9.0), (68, 9.0)])))
    ok = (run.BackgroundSettings(), ["pexels:1"], ["x"])
    monkeypatch.setattr(run, "night_background", night or (lambda *a: ok))
    monkeypatch.setattr(run, "_save_state", lambda s: None)
    seen = {}
    monkeypatch.setattr(run, "render", lambda req, t: seen.update(req=req) or (
        run.OUTPUT_DIR / "v.mp4", None, {"phraseAyahs": done, "firstTextEnd": 4.5}))
    return run.make_video({"history": list(history), "usedBackgrounds": [], "cursor": {}}, _base()), seen["req"]


ONE = [{"experiment": "look-2", "variant": "words-tall", "status": "PUBLISHED"}]


@pytest.mark.parametrize("done,history,name,platform", [
    (2, [], "words-tall", "tiktok"), (1, [], "words-tall-whole", "tiktok"),
    (2, ONE, "words", "tiktok-landscape"), (1, ONE, "words-whole", "tiktok-landscape")])
def test_variant_name_tells_shape_and_whether_text_followed_the_voice(monkeypatch, done, history, name, platform):
    job, req = _make(monkeypatch, done, history=history)
    assert job["variant"] == name and job["experiment"] == "look-2" and job["coverMs"] == 1000
    assert req.platform == platform and req.phraseText and req.fadeMs == 200 and req.introBlackMs == 0


def test_no_vertical_clip_makes_and_records_a_wide_video(monkeypatch):
    ok = (run.BackgroundSettings(), ["pexels:1"], ["x"])
    job, req = _make(monkeypatch, night=lambda total, cfg, used: None if cfg["platform"] == "tiktok" else ok)
    assert job["variant"] == "words" and req.platform == "tiktok-landscape" and req.text.arabic.size == 215
