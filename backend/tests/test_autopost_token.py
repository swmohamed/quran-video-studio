"""TikTok login kept in the TIKTOK_REFRESH_TOKEN secret: which refresh token access_token() uses."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, ".")

from autopost import tiktok  # noqa: E402


class R:
    status_code, content = 200, b"1"

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


def _setup(tmp_path: Path, tok: dict | None, seed: str, monkeypatch, refuse=()):
    tiktok.TOKEN_FILE = tmp_path / "tok.json"
    if tok is not None:
        tiktok.TOKEN_FILE.write_text(json.dumps(tok))
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "k")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "s")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    if seed:
        monkeypatch.setenv("TIKTOK_REFRESH_TOKEN", seed)
    else:
        monkeypatch.delenv("TIKTOK_REFRESH_TOKEN", raising=False)
    used: list[str] = []

    def post(url, data=None, **_):
        used.append(data["refresh_token"])
        if data["refresh_token"] in refuse:
            return R({"error": "invalid_grant", "error_description": "bad"})
        return R({"access_token": "A-" + data["refresh_token"], "refresh_token": "next",
                  "expires_in": 86400, "refresh_expires_in": 31536000, "scope": "video.list"})
    return used, mock.patch("requests.post", post)


def test_no_file_uses_secret(tmp_path, monkeypatch):
    used, p = _setup(tmp_path, None, "SEED", monkeypatch)
    with p:
        assert tiktok.access_token() == "A-SEED"
    assert used == ["SEED"]
    assert json.loads(tiktok.TOKEN_FILE.read_text())["refresh_token"] == "next"  # rotated one saved


def test_file_matching_secret_reuses_access_token(tmp_path, monkeypatch):
    tok = {"access_token": "live", "refresh_token": "SEED", "expires_at": time.time() + 999,
           "refresh_expires_at": time.time() + 9e6}
    used, p = _setup(tmp_path, tok, "SEED", monkeypatch)
    with p:
        assert tiktok.access_token() == "live"
    assert used == []


def test_secret_newer_than_cache_wins(tmp_path, monkeypatch):
    tok = {"access_token": "old", "refresh_token": "OLD", "expires_at": time.time() + 999,
           "refresh_expires_at": time.time() + 9e6}
    used, p = _setup(tmp_path, tok, "NEW", monkeypatch)
    with p:
        assert tiktok.access_token() == "A-NEW"
    assert used == ["NEW"]


def test_stale_secret_falls_back_to_cache_token(tmp_path, monkeypatch):
    tok = {"access_token": "x", "refresh_token": "CACHE", "expires_at": 0, "refresh_expires_at": time.time() + 9e6}
    used, p = _setup(tmp_path, tok, "STALE", monkeypatch, refuse={"STALE"})
    with p:
        assert tiktok.access_token() == "A-CACHE"
    assert used == ["STALE", "CACHE"]


def test_nothing_saved_says_run_login(tmp_path, monkeypatch):
    _, p = _setup(tmp_path, None, "", monkeypatch)
    with p:
        try:
            tiktok.access_token()
        except tiktok.TikTokError as e:
            assert "TikTok login workflow" in str(e)
        else:
            raise AssertionError("expected TikTokError")
