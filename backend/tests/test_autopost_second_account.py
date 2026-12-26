"""A second TikTok account: each video goes to its own account, with its own state, and one
account's failure neither stops nor repeats the other's post.
Run: python -m pytest tests/test_autopost_second_account.py"""
from __future__ import annotations

import datetime as dt
import json
import random

import pytest

from app.models.schemas import BackgroundSettings
from autopost import passages, run, stats, zernio

EXP = {"id": "look-2", "variants": [{"name": "words-tall", "background": "night"},
                                    {"name": "words", "background": "night"}]}


class Resp:
    def __init__(self, code, body):
        self.status_code, self._body, self.content, self.text = code, body, b"x", json.dumps(body)

    def json(self):
        return self._body


class Zernio:
    """Stands in for zernio.com: lists the accounts and records what is posted to which."""

    def __init__(self):
        # The second account is listed first, as a newly connected one may be.
        self.accounts = [{"_id": "id-two", "platform": "tiktok", "username": "second.one"},
                         {"_id": "id-main", "platform": "tiktok", "username": "SwMohamed"}]
        self.posts: list[tuple[str, str]] = []
        self.down: set[str] = set()

    def request(self, method, url, json=None, params=None, headers=None, timeout=None):
        if url.endswith("/accounts"):
            return Resp(200, {"accounts": self.accounts})
        if url.endswith("/media/presign"):
            return Resp(200, {"uploadUrl": "https://store/put", "publicUrl": "https://media/v.mp4"})
        acc = json["platforms"][0]["accountId"]
        if acc in self.down:
            return Resp(500, {"error": f"{acc} is down"})
        self.posts.append((acc, json["content"]))
        n = len(self.posts)
        return Resp(201, {"post": {"_id": f"p{n}", "status": "published", "platforms": [
            {"platform": "tiktok", "status": "published", "platformPostUrl": f"https://tt/video/{n}"}]}})


@pytest.fixture
def world(monkeypatch, tmp_path):
    z = Zernio()
    z.notes, z.clips = [], []
    monkeypatch.setenv("ZERNIO_API_KEY", "k")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.delenv("ZERNIO_TIKTOK_ACCOUNT_ID", raising=False)
    monkeypatch.setattr(run.telegram, "notify", z.notes.append)
    monkeypatch.setattr(zernio.requests, "request", z.request)
    monkeypatch.setattr(zernio.requests, "put", lambda *a, **k: Resp(200, {}))
    monkeypatch.setattr(run, "STATE_FILE", tmp_path / "autopost_state.json")
    monkeypatch.setattr(run, "OUTPUT_DIR", tmp_path)
    z.cfg = {"mode": "auto", "experiment": EXP, "reciters": ["husary"], "caption": "{surah}:{fromAyah}-{toAyah}",
             "zernio": {"username": "swmohamed"}, "secondUsername": "@Second.One"}
    monkeypatch.setattr(run, "CONFIG_FILE", tmp_path / "cfg.json")

    def background(total, cfg, used):
        clip = f"pexels:{len(z.clips)}"
        z.clips.append((clip, list(used)))
        return BackgroundSettings(id="night-sky"), [clip], ["Pexels / x"]

    def render(req, timeout_min=45):
        out = tmp_path / f"v{len(list(tmp_path.glob('*.mp4')))}.mp4"
        out.write_bytes(b"0")
        return out, None, {}

    monkeypatch.setattr(run, "night_background", background)
    monkeypatch.setattr(run, "render", render)
    monkeypatch.setattr(run, "rel_to_root", str)
    monkeypatch.setattr(run, "_ayah_durations", lambda s, a, b, r: [(n, 5.0) for n in range(a, b + 1)])

    def go(**kw):
        run.CONFIG_FILE.write_text(json.dumps(z.cfg), encoding="utf-8")
        return run.main(**kw)

    z.go = go
    z.state = lambda name="": json.loads(run._state_file(name).read_text(encoding="utf-8"))
    return z


def test_each_run_posts_one_video_to_each_account(world):
    for _ in range(4):
        assert world.go() == 0
    assert [acc for acc, _ in world.posts] == ["id-main", "id-two"] * 4
    assert len({text for _, text in world.posts}) == 8  # eight different passages
    main, two = world.state(), world.state("second")
    assert len(main["history"]) == len(two["history"]) == 4
    # each account takes its own turns through the looks
    assert [h["variant"] for h in main["history"]] == ["words-tall", "words"] * 2
    assert [h["variant"] for h in two["history"]] == ["words-tall", "words"] * 2
    # a clip just used on one account is kept off the other
    assert "pexels:0" in world.clips[1][1] and "pexels:1" in world.clips[2][1]
    assert main["usedBackgrounds"] == ["pexels:0", "pexels:2", "pexels:4", "pexels:6"]


def test_notes_name_the_account(world):
    world.go()
    assert "@swmohamed" in world.notes[0] and "@second.one" in world.notes[1]
    assert "words-tall" in world.notes[0] and "words-tall" not in world.notes[1]


@pytest.mark.parametrize("value", ["", "  ", "@", None])
def test_off_without_a_username(world, value):
    world.cfg["secondUsername"] = value
    assert world.go() == 0
    assert [acc for acc, _ in world.posts] == ["id-main"]
    assert not run._state_file("second").exists()
    assert "@" not in world.notes[0]


@pytest.mark.parametrize("broken, ok, name", [("id-main", "id-two", ""), ("id-two", "id-main", "second")])
def test_one_account_failing_leaves_the_other_alone(world, broken, ok, name):
    world.down = {broken}
    assert world.go() == 1
    assert [acc for acc, _ in world.posts] == [ok]
    waiting = world.state(name)["pending"]["caption"]
    assert world.state("" if name else "second")["pending"] is None
    assert any("is down" in n for n in world.notes)

    world.down = set()
    assert world.go() == 0
    # the failed video goes out once, to its own account; the other account gets a new one
    assert [text for acc, text in world.posts if acc == broken] == [waiting]
    good = [text for acc, text in world.posts if acc == ok]
    assert len(good) == 2 and good[0] != good[1]


def test_second_account_not_connected_yet(world):
    both = world.accounts
    world.accounts = both[1:]
    for n in (1, 2):  # the main account goes on as usual, with a note about the other each time
        assert world.go() == 1
        assert [acc for acc, _ in world.posts] == ["id-main"] * n
        assert "@second.one is not connected" in world.notes[-1]
    world.accounts = both
    waiting = world.state("second")["pending"]["caption"]
    assert world.go() == 0
    assert world.posts[-1] == ("id-two", waiting)


def test_the_settings_in_use():
    cfg = json.loads((run.ROOT / ".github" / "autopost.json").read_text(encoding="utf-8"))
    first, second = zernio.handle(cfg["zernio"]["username"]), zernio.handle(cfg["secondUsername"])
    assert (first, second) == ("swmohamed", "marfa.ayat")
    assert run._second_problem(cfg, first, second) == ""


def test_main_account_missing_never_uses_the_other(world):
    world.cfg["secondUsername"] = ""
    world.accounts = world.accounts[:1]
    assert world.go() == 1
    assert world.posts == [] and "@swmohamed is not connected" in world.notes[0]


def test_id_variable_cannot_send_both_to_one_account(world, monkeypatch):
    monkeypatch.setenv("ZERNIO_TIKTOK_ACCOUNT_ID", "id-two")
    world.go()
    assert [acc for acc, _ in world.posts] == ["id-main", "id-two"]


@pytest.mark.parametrize("change, second", [({}, "swmohamed"), ({"mode": "approval"}, "second.one"),
                                            ({"zernio": {}}, "second.one"), ({"poster": "tiktok"}, "second.one")])
def test_second_account_refuses_settings_it_cannot_post_with(world, monkeypatch, change, second):
    world.cfg["secondUsername"] = second
    monkeypatch.setattr(run, "handle", lambda job, state, cfg: "done")
    world.cfg.update(change)
    assert world.go() == 1
    assert not run._state_file("second").exists()
    assert "second account" in world.notes[-1] or "must differ" in world.notes[-1]


def test_existing_state_carries_on(world):
    old = {"cursor": {"surah": 1, "ayah": 1}, "pending": None, "usedBackgrounds": ["pexels:9"],
           "history": [{"experiment": "look-2", "variant": "words-tall", "status": "published"}],
           "passages": {"lastUsed": {"67:1-4": dt.date.today().isoformat()}, "cycle": ["2:255-255", "67:1-4"]}}
    run.STATE_FILE.write_text(json.dumps(old), encoding="utf-8")
    world.go()
    main = world.state()
    assert [h["variant"] for h in main["history"]] == ["words-tall", "words"]
    assert main["passages"]["lastUsed"]["67:1-4"] and "account" not in main


def test_stats_read_the_main_account_only(world, monkeypatch):
    world.go()
    monkeypatch.setattr(stats, "STATE_FILE", run.STATE_FILE)
    assert [p["url"] for p in stats._posts()] == ["https://tt/video/1"]


def test_several_accounts_and_no_name_is_an_error(world):
    with pytest.raises(zernio.ZernioError, match="Several TikTok accounts"):
        zernio.tiktok_account()
    world.accounts = world.accounts[:1]
    assert zernio.tiktok_account()["_id"] == "id-two"


@pytest.mark.parametrize("typed", ["ayat.test", "@Ayat.Test ", "https://www.tiktok.com/@ayat.test?lang=ar",
                                   "tiktok.com/@ayat.test/video/1"])
def test_username_as_pasted(typed):
    assert zernio.handle(typed) == "ayat.test"


def test_profile_link_also_names_the_account(world):
    world.accounts[0] = {"_id": "id-two", "platform": "tiktok", "username": "Some Display Name",
                         "profileUrl": "https://www.tiktok.com/@second.one"}
    assert zernio.tiktok_account("second.one")["_id"] == "id-two"


def test_two_accounts_keep_apart_for_months():
    """3 posts a day each for 120 days, with the real passages and the real day rules."""
    items = passages.load(run.DATA_DIR / "passages.json")
    states, rng, used = ({}, {}), random.Random(7), ({}, {})
    closest, ruled = 999, [0, 0]
    for n in range(120):
        for hour in (6, 19, 22):
            now = dt.datetime(2026, 12, 27, hour, 7) + dt.timedelta(days=n)
            for me in (0, 1):
                p = passages.pick(items, states[me], now, {}, rng, others=states[1 - me].get("lastUsed"))
                if p["id"] in used[1 - me]:
                    closest = min(closest, (now.date() - used[1 - me][p["id"]]).days)
                used[me][p["id"]] = now.date()
                ruled[me] += hour == 22 and "night" in p.get("tags", [])
    assert closest >= 7
    assert min(ruled) >= 100  # both keep their night verses in the late slot
