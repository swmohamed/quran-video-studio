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


def _live_cfg():
    cfg = {**run.DEFAULTS, **LIVE, "style": {**run.DEFAULTS["style"], **LIVE["style"]}}
    return run.variant_config(cfg, LIVE["experiment"]["variants"][0])


def _names(surah, reciter="ياسر الدوسري"):
    plain = run.plain(qsvc.get_surah(surah)["arabicName"])
    return {"surahAr": qsvc.get_surah(surah)["arabicName"], "surahEn": "", "reciter": "", "reciterAr": reciter,
            "surahPlain": plain, "reciterTag": reciter.replace(" ", "_"), "surahTag": "سورة_" + plain.replace(" ", "_")}


def test_live_look_shows_picture_and_verse_from_the_first_frame():
    cfg = _live_cfg()
    assert LIVE["experiment"]["id"] == "look-2" and [v["name"] for v in LIVE["experiment"]["variants"]] == ["words"]
    assert cfg["introBlackMs"] == 0 and cfg["introFadeMs"] == 0
    assert cfg["phraseText"] is True and cfg["translation"] == "none" and cfg["clipCandidates"] == 3
    ts = run.text_style(cfg)
    assert ts.arabic.size == 215 and ts.arabic.weight == 500 and ts.glow and not ts.header.show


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


@pytest.mark.parametrize("done,name", [(2, "words"), (1, "words-whole")])
def test_variant_name_tells_whether_text_followed_the_voice(monkeypatch, done, name):
    monkeypatch.setattr(run, "reciter_for_today", lambda c: {"id": "dosari", "name": "Y", "arabicName": "ياسر الدوسري"})
    monkeypatch.setattr(run, "next_passage", lambda *a: ({"id": "p", "to": 68, "title": "عباد الرحمن"},
                                                         (25, 67, 68, [(67, 9.0), (68, 9.0)])))
    monkeypatch.setattr(run, "night_background", lambda *a: (run.BackgroundSettings(), ["pexels:1"], ["x"]))
    monkeypatch.setattr(run, "_save_state", lambda s: None)
    seen = {}
    monkeypatch.setattr(run, "render", lambda req, t: seen.update(req=req) or (
        run.OUTPUT_DIR / "v.mp4", None, {"phraseAyahs": done, "firstTextEnd": 4.5}))
    cfg = {**run.DEFAULTS, **LIVE, "style": {**run.DEFAULTS["style"], **LIVE["style"]}}
    job = run.make_video({"history": [], "usedBackgrounds": [], "cursor": {}}, cfg)
    assert job["variant"] == name and job["experiment"] == "look-2" and job["coverMs"] == 1000
    assert seen["req"].phraseText and seen["req"].fadeMs == 200 and seen["req"].introBlackMs == 0
