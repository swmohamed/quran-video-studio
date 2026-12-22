"""Short phrases in step with the reciter: the ayah's text is never changed, cuts never leave a
misleading piece on screen, and timing comes only from the recording's own word timestamps."""
import json

import pytest

from app.models.schemas import TextSettings
from app.renderer import jobs, phrases, text as rtext
from app.renderer.timeline import Segment
from app.services import quran as qsvc, surah_audio


def _ayah(surah, ayah):
    return next(a["arabic"] for a in qsvc._verses_file(surah)["ayahs"] if a["ayah"] == ayah)


def _cut(surah, ayah):
    return [" ".join(phrases.bare(w) for w, _ in phrases.words_of(p.text)) for p in phrases.split(_ayah(surah, ayah))]


def test_whole_mushaf_text_is_kept_word_for_word():
    for surah in range(1, 115):
        for a in qsvc._verses_file(surah)["ayahs"]:
            parts = phrases.split(a["arabic"])
            assert " ".join(p.text for p in parts) == " ".join(a["arabic"].split())
            assert parts[0].first == 1 and parts[-1].last == len(phrases.words_of(a["arabic"]))
            assert all(b.first == p.last + 1 for p, b in zip(parts, parts[1:]))
            assert all(p.last - p.first < phrases.MAX_WORDS + 3 for p in parts)


def test_no_phrase_in_the_mushaf_ends_on_a_negation_or_splits_illa():
    for surah in range(1, 115):
        for a in qsvc._verses_file(surah)["ayahs"]:
            toks = phrases.words_of(a["arabic"])
            words = [w for w, _ in toks]
            for p in phrases.split(a["arabic"])[:-1]:
                if toks[p.last - 1][1]:
                    continue  # the mushaf itself marks a pause here
                assert not phrases.misleading_cut(words, p.last), (surah, a["ayah"], p.text)


def test_tawhid_is_never_cut():
    assert "الله لا إله إلا هو" in _cut(2, 255)
    assert "لا إله إلا هو" in _cut(2, 163)
    assert any(p.endswith("لا إله إلا أنت") for p in _cut(21, 87))


def test_short_ayah_stays_one_phrase():
    assert len(phrases.split(_ayah(112, 1))) == 1


# Word timestamps of 32:15 as published for Yasser Al-Dosari: he goes back and repeats words 10-12.
REPEAT = [[1, 232810, 234360], [2, 234360, 235120], [3, 235120, 236530], [4, 236590, 237470], [5, 237470, 238120],
          [6, 238120, 239140], [7, 239140, 239770], [8, 239770, 240680], [9, 240680, 242440], [10, 242440, 243760],
          [11, 243760, 244710], [12, 244710, 246300], [10, 246300, 247620], [11, 247620, 248550],
          [12, 248550, 249640], [13, 249640, 250420], [14, 250420, 250930], [15, 250930, 255190]]


def test_timed_covers_the_ayah_without_gaps():
    out = phrases.timed(_ayah(32, 15), REPEAT, 0.0, 22.42, 232.81)
    assert out[0][1] == 0.0 and out[-1][2] == 22.42
    assert all(a[2] == b[1] for a, b in zip(out, out[1:]))
    assert all(b - a >= phrases.MIN_SECONDS for _, a, b in out)
    for p, start, _ in out[1:]:  # each phrase appears when its first word is said
        assert start == pytest.approx(REPEAT[[w[0] for w in REPEAT].index(p.first)][1] / 1000 - 232.81)


def test_a_repeated_phrase_is_shown_again():
    text = _ayah(62, 10)  # 15 words
    first = phrases.split(text)[1]
    words = [[n, n * 1000, n * 1000 + 1000] for n in range(1, first.last + 1)]
    t = first.last + 1
    for n in [*range(1, 16)]:  # starts over from the beginning
        words.append([n, t * 1000, t * 1000 + 1000])
        t += 1
    out = phrases.timed(text, words, 0.0, float(t), 1.0)
    assert [p.first for p, _, _ in out][:4] == [1, first.first, 1, first.first]


@pytest.mark.parametrize("words", [None, [], REPEAT[:-1], [[n + 1, a, b] for n, a, b in REPEAT], [["x", 1, 2]]])
def test_unusable_word_times_keep_the_ayah_whole(words):
    assert phrases.timed(_ayah(32, 15), words, 0.0, 22.4, 232.81) is None


def test_words_outside_the_ayah_keep_it_whole():
    assert phrases.timed(_ayah(32, 15), REPEAT, 0.0, 5.0, 232.81) is None


def test_segments_mark_only_the_last_phrase():
    seg = [Segment(32, 15, None, 22.42, 0.0, 22.42), Segment(32, 16, None, 19.0, 22.42, 41.4)]
    ayat = [{"ayah": 15, "arabic": _ayah(32, 15)}, {"ayah": 16, "arabic": _ayah(32, 16)}]
    out, done = jobs.phrase_segments(seg, ayat, [{"ayah": 15, "words": REPEAT}, {"ayah": 16}], 232.81)
    assert done == 1
    assert out[-1] is seg[1] and out[-1].text is None      # no word times: whole ayah, as before
    assert [s.ends_ayah for s in out[:-1]] == [False] * (len(out) - 2) + [True]
    assert " ".join(s.text for s in out[:-1]) == _ayah(32, 15)


def test_marker_only_where_the_ayah_ends(monkeypatch):
    drawn = []
    monkeypatch.setattr(rtext, "draw_ayah_marker", lambda *a, **k: drawn.append(a[2]))
    ts = TextSettings()
    recs = [{"surah": 112, "ayah": 1, "arabic": "قُلْ هُوَ", "endsAyah": e} for e in (False, True)]
    lay = rtext.compute_layout(112, recs, lambda a: None, ts, 960, 540, 0.4, wide=True)
    for rec in recs:
        rtext.render_ayah_overlay(rec, None, ts, lay, 960, 540, 0.4)
    assert drawn == [1]


def test_glow_adds_a_shadow_and_keeps_the_letters():
    ts = TextSettings()
    rec = [{"surah": 112, "ayah": 1, "arabic": "قُلْ هُوَ", "endsAyah": False}]
    lay = rtext.compute_layout(112, rec, lambda a: None, ts, 960, 540, 0.4)
    plain = rtext.render_ayah_overlay(rec[0], None, ts, lay, 960, 540, 0.4)
    ts.glow = True
    glow = rtext.render_ayah_overlay(rec[0], None, ts, lay, 960, 540, 0.4)
    solid = [i for i, p in enumerate(plain.getdata()) if p[3] == 255]
    g = list(glow.getdata())
    assert solid and all(g[i][:3] == (245, 241, 232) for i in solid)
    assert sum(p[3] > 0 for p in g) > 2 * sum(p[3] > 0 for p in plain.getdata())


QDC = {"audio_files": [{"audio_url": "https://a/1.mp3", "duration": 9000, "verse_timings": [
    {"verse_key": f"108:{n}", "timestamp_from": n * 1000, "timestamp_to": n * 1000 + 900,
     "segments": [[1, n * 1000, n * 1000 + 400], [2, n * 1000 + 400, n * 1000 + 900], [3]]} for n in (1, 2, 3)]}]}


@pytest.fixture
def qdc(monkeypatch, tmp_path):
    calls = []

    class R:
        def raise_for_status(self): ...
        def json(self): return json.loads(json.dumps(QDC))

    monkeypatch.setattr(surah_audio, "TIMINGS_CACHE_DIR", tmp_path)
    monkeypatch.setattr(surah_audio, "_mem_cache", {})
    monkeypatch.setattr(surah_audio.requests, "get", lambda *a, **k: calls.append(a) or R())
    return calls, tmp_path / "qdc7_108.json"


def _old_copy(url="https://a/1.mp3"):
    return {"audio_url": url, "duration_ms": 9000, "timings": [{"ayah": n, "from_ms": n, "to_ms": n} for n in (1, 2)]}


def test_word_times_are_kept_from_the_source(qdc):
    info = surah_audio.fetch_timings("qdc", 7, 108)
    assert info["timings"][0]["words"] == [[1, 1000, 1400], [2, 1400, 1900]]
    assert info["timings"][0]["word_from_ms"] == 1000


def test_older_saved_timings_are_fetched_again_only_when_words_are_needed(qdc):
    calls, path = qdc
    path.write_text(json.dumps(_old_copy()))
    assert "words" not in surah_audio.fetch_timings("qdc", 7, 108)["timings"][0] and not calls
    assert surah_audio.fetch_timings("qdc", 7, 108, need_words=True)["timings"][0]["words"]
    assert len(calls) == 1 and "_pid" not in json.loads(path.read_text())
    surah_audio.fetch_timings("qdc", 7, 108, need_words=True)
    assert len(calls) == 1


def test_saved_timings_stay_when_the_source_changed_recording_or_is_down(qdc, monkeypatch):
    calls, path = qdc
    path.write_text(json.dumps(_old_copy("https://a/other.mp3")))
    assert surah_audio.fetch_timings("qdc", 7, 108, need_words=True)["audio_url"] == "https://a/other.mp3"
    monkeypatch.setitem(surah_audio._FETCHERS, "qdc", lambda *a: (_ for _ in ()).throw(OSError("down")))
    assert surah_audio.fetch_timings("qdc", 7, 108, need_words=True)["duration_ms"] == 9000
