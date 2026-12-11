"""Zernio posting, and a Post press that is kept with the video so a failed post retries."""
import json

import pytest

from autopost import run, zernio


class Resp:
    def __init__(self, code, body=None):
        self.status_code, self._body = code, body
        self.content = b"x" if body is not None else b""
        self.text = json.dumps(body)

    def json(self):
        return self._body


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("ZERNIO_API_KEY", "k")
    monkeypatch.delenv("ZERNIO_TIKTOK_ACCOUNT_ID", raising=False)
    sent: list = []
    replies = {"post": Resp(201, {"post": {"_id": "p1", "status": "published", "platforms": [
        {"platform": "tiktok", "status": "published", "platformPostUrl": "https://tt/v/1"}]}})}

    def request(method, url, json=None, params=None, headers=None, timeout=None):
        sent.append((method, url.rsplit("/v1", 1)[1], json, params, headers))
        if url.endswith("/accounts"):
            return Resp(200, {"accounts": [{"_id": "acc1", "platform": "tiktok", "username": "SwMohamed",
                                            "isActive": True}]})
        if url.endswith("/media/presign"):
            return Resp(200, {"uploadUrl": "https://store/put", "publicUrl": "https://media/v.mp4"})
        return replies["post"]

    def put(url, data=None, headers=None, timeout=None):
        sent.append(("PUT", url, None, None, headers))
        return Resp(200)

    monkeypatch.setattr(zernio.requests, "request", request)
    monkeypatch.setattr(zernio.requests, "put", put)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 10)
    return sent, replies, video


def test_posts_publicly_to_connected_account(api):
    sent, _, video = api
    res = zernio.post_video(video, "سورة الفرقان", {"privacy": "PUBLIC_TO_EVERYONE"})
    assert res == {"publishId": "p1", "status": "published", "url": "https://tt/v/1"}
    put = [s for s in sent if s[0] == "PUT"][0]
    assert "Authorization" not in put[4]  # storage upload never gets the API key
    body = [s for s in sent if s[1] == "/posts"][0][2]
    assert body["platforms"] == [{"platform": "tiktok", "accountId": "acc1"}]
    assert body["mediaItems"] == [{"type": "video", "url": "https://media/v.mp4"}]
    assert body["tiktokSettings"]["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert body["tiktokSettings"]["content_preview_confirmed"] is True
    assert body["publishNow"] is True


def test_failed_platform_raises(api):
    _, replies, video = api
    replies["post"] = Resp(207, {"post": {"status": "failed"},
                                 "platformResults": [{"platform": "tiktok", "error": "privacy not allowed"}]})
    with pytest.raises(zernio.ZernioError, match="privacy not allowed"):
        zernio.post_video(video, "c", {})


def test_duplicate_counts_as_posted(api):
    _, replies, video = api
    replies["post"] = Resp(409, {"error": "duplicate_content", "existingPostId": "p0"})
    assert zernio.post_video(video, "c", {})["publishId"] == "p0"


def _job():
    return {"file": "x.mp4", "caption": "c", "surah": 25, "fromAyah": 73, "toAyah": 75, "reciter": "r",
            "surahAr": "الفرقان", "surahEn": "Al-Furqan", "reciterAr": "r", "next": {"surah": 1, "ayah": 1}}


@pytest.fixture
def flow(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(run.telegram, "notify", lambda *a, **k: None)
    cfg = {**run.DEFAULTS, "mode": "approval", "deleteAfterPost": False}
    return cfg


def test_post_press_is_kept_when_posting_fails(monkeypatch, flow):
    job = _job()
    state = {"pending": job, "history": []}
    monkeypatch.setattr(run, "_approve", lambda *a: "post")
    monkeypatch.setattr(run, "_post", lambda *a: (_ for _ in ()).throw(zernio.ZernioError("down")))
    with pytest.raises(zernio.ZernioError):
        run.handle(job, state, flow)
    assert state["pending"]["decision"] == "post"

    # next run: no new press needed
    monkeypatch.setattr(run, "_approve", lambda *a: pytest.fail("asked again"))
    monkeypatch.setattr(run, "_post", lambda *a: {"publishId": "p1", "status": "published", "url": ""})
    assert run.handle(job, state, flow) == "done"
    assert state["pending"] is None and state["history"][-1]["publishId"] == "p1"


def test_auto_mode_posts_and_notifies(monkeypatch, flow):
    notes: list = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(run.telegram, "notify", notes.append)
    monkeypatch.setattr(run, "_approve", lambda *a: pytest.fail("auto mode asked for approval"))
    monkeypatch.setattr(run, "_post", lambda *a: {"publishId": "p1", "status": "published", "url": "https://tt/v/1"})
    job = {**_job(), "reciterAr": "المنشاوي"}
    state = {"pending": job, "history": []}
    assert run.handle(job, state, {**flow, "mode": "auto"}) == "done"
    assert state["pending"] is None
    assert len(notes) == 1 and "https://tt/v/1" in notes[0]


def test_auto_mode_honors_skip_on_old_approval_video(monkeypatch, flow):
    monkeypatch.setattr(run.telegram, "wait_decision", lambda key, state, t: "skip")
    monkeypatch.setattr(run, "_post", lambda *a: pytest.fail("posted a skipped video"))
    job = {**_job(), "sentToTelegram": True, "reciterAr": "r"}
    state = {"pending": job, "history": []}
    assert run.handle(job, state, {**flow, "mode": "auto"}) == "done"
    assert state["history"][-1]["status"] == "SKIPPED"


def test_auto_mode_posts_old_approval_video_without_answer(monkeypatch, flow):
    monkeypatch.setattr(run.telegram, "wait_decision", lambda key, state, t: None)
    monkeypatch.setattr(run, "_post", lambda *a: {"publishId": "p2", "status": "published", "url": ""})
    job = {**_job(), "sentToTelegram": True, "reciterAr": "r"}
    state = {"pending": job, "history": []}
    assert run.handle(job, state, {**flow, "mode": "auto"}) == "done"
    assert state["history"][-1]["publishId"] == "p2"


def test_auto_mode_failure_is_reported(monkeypatch, tmp_path):
    notes: list = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(run.telegram, "notify", notes.append)
    monkeypatch.setattr(run, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(run, "OUTPUT_DIR", tmp_path)
    cfgfile = tmp_path / "cfg.json"
    cfgfile.write_text('{"mode": "auto"}', encoding="utf-8")
    monkeypatch.setattr(run, "CONFIG_FILE", cfgfile)
    monkeypatch.setattr(run, "make_video", lambda *a: (_ for _ in ()).throw(RuntimeError("render broke")))
    assert run.main() == 1
    assert notes and "render broke" in notes[0]


def test_wait_url_polls_until_link(monkeypatch):
    monkeypatch.setenv("ZERNIO_API_KEY", "k")
    answers = iter([
        Resp(200, {"post": {"status": "publishing", "platforms": [{"platform": "tiktok", "status": "uploading"}]}}),
        Resp(200, {"post": {"status": "published", "platforms": [
            {"platform": "tiktok", "status": "published", "platformPostUrl": "https://tt/v/9"}]}}),
    ])
    paths: list = []

    def request(method, url, **kw):
        paths.append(url.rsplit("/v1", 1)[1])
        return next(answers)

    monkeypatch.setattr(zernio.requests, "request", request)
    monkeypatch.setattr(zernio.time, "sleep", lambda s: None)
    got = zernio.wait_url("p9", timeout_s=600, every=20)
    assert got["url"] == "https://tt/v/9" and paths == ["/posts/p9", "/posts/p9"]


def test_wait_url_gives_up_without_link(monkeypatch):
    monkeypatch.setenv("ZERNIO_API_KEY", "k")
    monkeypatch.setattr(zernio.requests, "request", lambda *a, **k: Resp(200, {"post": {"platforms": [
        {"platform": "tiktok", "status": "uploading"}]}}))
    monkeypatch.setattr(zernio.time, "sleep", lambda s: None)
    got = zernio.wait_url("p9", timeout_s=0, every=20)
    assert got == {"status": "uploading", "url": "", "error": ""}


@pytest.mark.parametrize("later, expect", [
    ({"status": "published", "url": "https://tt/v/5", "error": ""}, "https://tt/v/5"),
    ({"status": "uploading", "url": "", "error": ""}, "لسه بيتجهز"),
    ({"status": "failed", "url": "", "error": "spam check"}, "spam check"),
])
def test_note_carries_link_or_reason(monkeypatch, flow, later, expect):
    notes: list = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(run.telegram, "notify", notes.append)
    monkeypatch.setattr(run.zernio, "post_video", lambda *a: {"publishId": "p5", "status": "uploading", "url": ""})
    monkeypatch.setattr(run.zernio, "wait_url", lambda pid, t: later)
    job = _job()
    state = {"pending": job, "history": []}
    assert run.handle(job, state, {**flow, "mode": "auto"}) == "done"
    assert len(notes) == 1 and expect in notes[0]
    assert state["pending"] is None
