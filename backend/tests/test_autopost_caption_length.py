"""Auto-post captions open with the verse's own words and end with a comment line, and clips
are cut near clipTargetSeconds at a whole ayah, carrying on from there next time."""
import pytest

from app.services import quran as qsvc
from autopost import passages as passlib, run

NAMES = {"surahAr": "البقرة", "surahEn": "Al-Baqara", "reciter": "r", "reciterAr": "ماهر المعيقلي"}


def test_opening_is_short_verse_whole():
    assert run.opening(74, 11, 13) == "ذَرْنِى وَمَنْ خَلَقْتُ وَحِيدًۭا"


def test_opening_stops_at_a_pause_sign():
    text = run.opening(2, 255, 255)
    first = qsvc.get_ayat(2, 255, 255)[0]["arabic"].split()
    assert text.split()[:6] == first[:6]
    assert len(text.split()) <= 12
    assert not any(ch in run.PAUSE_MARKS for ch in text)
    assert "…" not in text


def test_opening_adds_next_ayah_after_letters():
    assert run.opening(2, 1, 4).startswith("الٓمٓ ذَٰلِكَ ٱلْكِتَٰبُ")


def test_opening_without_pause_is_cut_with_ellipsis():
    text = run.opening(19, 23, 25, max_words=6)
    assert text.endswith(" …") and len(text.split()) == 7


def test_caption_order_and_comment_rotates():
    cfg = dict(run.DEFAULTS)
    c0 = run.build_caption(cfg, NAMES, 2, 255, 255, "آية الكرسي", [], 0)
    c1 = run.build_caption(cfg, NAMES, 2, 255, 255, "آية الكرسي", [], 1)
    lines = c0.split("\n")
    assert lines[0] == run.caption_text(run.opening(2, 255, 255))
    assert lines[1] == "آية الكرسي"
    assert lines[2] == "سورة البقرة (Al-Baqara) - الآية 255"
    assert lines[4] == cfg["commentPrompts"][0]
    assert lines[-1].startswith("#quran")
    assert c1.split("\n")[4] == cfg["commentPrompts"][1]
    assert len(c0) < 2200


def test_caption_without_prompts_has_no_empty_line():
    cfg = {**run.DEFAULTS, "commentPrompts": []}
    cap = run.build_caption(cfg, NAMES, 74, 11, 13, "", [], 0)
    assert "\n\n" not in cap and cap.split("\n")[1] == "سورة البقرة (Al-Baqara) - الآيات 11-13"


def test_old_template_keeps_title_first():
    cfg = {**run.DEFAULTS, "caption": "سورة {surahAr} - الآيات {fromAyah}-{toAyah}"}
    assert run.build_caption(cfg, NAMES, 2, 255, 255, "آية الكرسي") == "آية الكرسي\nسورة البقرة - الآية 255"


def test_near_target_picks_closest_whole_ayah():
    durs = [(1, 8.0), (2, 9.0), (3, 7.0), (4, 12.0)]
    assert run.near_target(durs, 20, 30) == durs[:2]            # 17 s is nearer 20 than 24 s
    assert run.near_target(durs[:3], 20, 30) == durs[:3]        # 24 s fits in 30: kept whole
    assert run.near_target([(1, 50.0), (2, 10.0)], 20, 30) == [(1, 50.0)]  # one long ayah stays
    assert run.near_target([(1, 4.0), (2, 4.0), (3, 30.0)], 20, 30) == [(1, 4.0), (2, 4.0)]


@pytest.fixture
def fake(monkeypatch):
    durs = {a: 6.0 for a in range(1, 300)}
    monkeypatch.setattr(run, "_ayah_durations",
                        lambda s, a0, a1, r: [(a, durs[a]) for a in range(a0, a1 + 1)])
    chosen = {}
    monkeypatch.setattr(passlib, "pick", lambda *a, **k: chosen["p"])
    monkeypatch.setattr(passlib, "load", lambda path: [chosen["p"]])
    return chosen


def test_passage_is_cut_then_carries_on(fake):
    fake["p"] = {"id": "67:1-8", "surah": 67, "from": 1, "to": 8}
    state, cfg = {}, dict(run.DEFAULTS)
    _, (_, a0, a1, _) = run.next_passage(state, cfg, "r")
    assert (a0, a1) == (1, 3)                       # 18 s, nearest to 20
    assert state["passages"]["resume"]["67:1-8"] == 4
    _, (_, a0, a1, _) = run.next_passage(state, cfg, "r")
    assert (a0, a1) == (4, 8)                       # the rest is 30 s: fits, so the end
    assert "67:1-8" not in state["passages"]["resume"]
    _, (_, a0, _, _) = run.next_passage(state, cfg, "r")
    assert a0 == 1


def test_whole_short_surah_is_not_cut(fake):
    fake["p"] = {"id": "109:1-6", "surah": 109, "from": 1, "to": 6}
    _, (_, a0, a1, _) = run.next_passage({}, dict(run.DEFAULTS), "r")
    assert (a0, a1) == (1, 6)                       # 36 s, but a whole surah stays whole


def test_target_zero_keeps_old_behaviour(fake):
    fake["p"] = {"id": "67:1-8", "surah": 67, "from": 1, "to": 8}
    _, (_, a0, a1, _) = run.next_passage({}, {**run.DEFAULTS, "clipTargetSeconds": 0}, "r")
    assert (a0, a1) == (1, 8)
