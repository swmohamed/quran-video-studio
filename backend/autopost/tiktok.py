"""TikTok Content Posting API client: OAuth (desktop PKCE), token refresh, upload, status.

Docs: https://developers.tiktok.com/docs/en/content-posting-api-get-started
Secrets come from env vars (TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET); the token
file data/tiktok_token.json is git-ignored.
"""
from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import secrets
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from app.core.config import DATA_DIR

API = "https://open.tiktokapis.com/v2"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_FILE = DATA_DIR / "tiktok_token.json"
REDIRECT_PORT = int(os.environ.get("TIKTOK_REDIRECT_PORT", "8765"))
REDIRECT_URI = os.environ.get("TIKTOK_REDIRECT_URI", f"http://localhost:{REDIRECT_PORT}/callback/")
SINGLE_CHUNK_MAX = 64 * 1024 * 1024
CHUNK = 10 * 1024 * 1024
# user.info.stats + video.list: followers and per-video views for data/stats.json (autopost stats).
SCOPES = "user.info.basic,user.info.stats,video.list,video.publish,video.upload"


class TikTokError(RuntimeError):
    pass


def _client() -> tuple[str, str]:
    key, secret = os.environ.get("TIKTOK_CLIENT_KEY", ""), os.environ.get("TIKTOK_CLIENT_SECRET", "")
    if not key or not secret:
        raise TikTokError("Set TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET environment variables.")
    return key, secret


def _save_token(tok: dict) -> dict:
    if os.environ.get("GITHUB_ACTIONS"):  # keep rotated tokens out of public Actions logs
        print(f"::add-mask::{tok['access_token']}\n::add-mask::{tok['refresh_token']}")
    now = time.time()
    tok["expires_at"] = now + int(tok.get("expires_in", 0)) - 120
    tok["refresh_expires_at"] = now + int(tok.get("refresh_expires_in", 0))
    TOKEN_FILE.write_text(json.dumps(tok, indent=2), encoding="utf-8")
    return tok


def _token_request(data: dict) -> dict:
    key, secret = _client()
    r = requests.post(f"{API}/oauth/token/", data={"client_key": key, "client_secret": secret, **data},
                      headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
    body = r.json() if r.content else {}
    if r.status_code != 200 or "access_token" not in body:
        raise TikTokError(f"Token request failed: {body.get('error')} {body.get('error_description')}")
    return _save_token(body)


def login(scopes: str = SCOPES) -> dict:
    """One-time browser login. Opens TikTok, catches the redirect on localhost."""
    key, _ = _client()
    verifier = secrets.token_urlsafe(64)[:96]
    # TikTok desktop docs: code_challenge = hex(SHA256(code_verifier)).
    challenge = hashlib.sha256(verifier.encode()).hexdigest()
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_key": key, "scope": scopes, "response_type": "code", "redirect_uri": REDIRECT_URI,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
    })
    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h3>Done - you can close this tab.</h3>".encode())

        def log_message(self, *a):
            pass

    print("Opening TikTok login. If the browser does not open, visit:\n" + url)
    webbrowser.open(url)
    srv = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT), H)
    while "code" not in got and "error" not in got:
        srv.handle_request()
    srv.server_close()
    if got.get("state") != state:
        raise TikTokError("OAuth state mismatch; try again.")
    if "error" in got:
        raise TikTokError(f"Login refused: {got.get('error')} {got.get('error_description', '')}")
    return _token_request({"code": got["code"], "grant_type": "authorization_code",
                           "redirect_uri": REDIRECT_URI, "code_verifier": verifier})


def _ci_pkce() -> tuple[str, str]:
    """Verifier + state that two separate GitHub Actions runs can both rebuild from AUTOPOST_STATE_KEY."""
    key = os.environ.get("AUTOPOST_STATE_KEY") or os.environ.get("STATE_KEY") or ""
    if not key:
        raise TikTokError("Set the AUTOPOST_STATE_KEY secret.")
    client_key, _ = _client()
    verifier = hmac.new(key.encode(), f"pkce:{client_key}".encode(), hashlib.sha256).hexdigest()  # 64 chars
    state = hmac.new(key.encode(), f"state:{client_key}".encode(), hashlib.sha256).hexdigest()[:24]
    return verifier, state


def login_url() -> str:
    """Step 1 of the browser-free login: the URL to open and approve."""
    verifier, state = _ci_pkce()
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_key": _client()[0], "scope": SCOPES, "response_type": "code", "redirect_uri": REDIRECT_URI,
        "state": state, "code_challenge": hashlib.sha256(verifier.encode()).hexdigest(),
        "code_challenge_method": "S256"})


def login_with_code(pasted: str) -> dict:
    """Step 2: accepts the code, or the whole localhost address it was in."""
    verifier, state = _ci_pkce()
    pasted = pasted.strip()
    if "code=" in pasted:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query or pasted.split("?", 1)[-1])
        if q.get("state", [state])[0] != state:
            raise TikTokError("This address is from another login attempt; run step 1 again.")
        code = q["code"][0]
    else:
        code = urllib.parse.unquote(pasted)
    return _token_request({"code": code, "grant_type": "authorization_code",
                           "redirect_uri": REDIRECT_URI, "code_verifier": verifier})


def access_token() -> str:
    """A valid access token. Refresh tokens rotate, and each new one is saved to the token
    file at once; on GitHub, state-save also copies it into the TIKTOK_REFRESH_TOKEN secret
    (when SECRETS_TOKEN is set), so the secret holds the newest refresh token and survives a
    lost Actions cache."""
    seed = (os.environ.get("TIKTOK_REFRESH_TOKEN") or "").strip()
    tok = json.loads(TOKEN_FILE.read_text(encoding="utf-8")) if TOKEN_FILE.exists() else None
    if tok and (not seed or tok.get("refresh_token") == seed):
        if time.time() < tok.get("expires_at", 0):
            return tok["access_token"]
        if time.time() >= tok.get("refresh_expires_at", 0):
            raise TikTokError("TikTok login expired. Run the TikTok login workflow (or: python -m autopost login).")
        return _token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})["access_token"]
    # No token file, or the secret differs from it: try the secret first (it is updated on every
    # rotation), then the file's own refresh token in case the secret could not be updated.
    tries = [rt for rt in (seed, (tok or {}).get("refresh_token")) if rt]
    if not tries:
        raise TikTokError("Not logged in. Run the TikTok login workflow (or: python -m autopost login).")
    err: TikTokError | None = None
    for rt in dict.fromkeys(tries):
        try:
            return _token_request({"grant_type": "refresh_token", "refresh_token": rt})["access_token"]
        except TikTokError as e:
            err = e
    raise err  # type: ignore[misc]


def _api(path: str, body: dict | None = None) -> dict:
    r = requests.post(f"{API}{path}", json=body or {}, timeout=30, headers={
        "Authorization": f"Bearer {access_token()}", "Content-Type": "application/json; charset=UTF-8"})
    data = r.json() if r.content else {}
    err = data.get("error") or {}
    if r.status_code != 200 or err.get("code") not in (None, "ok"):
        raise TikTokError(f"{path}: {err.get('code')} {err.get('message')} (log_id {err.get('log_id')})")
    return data.get("data") or {}


def granted_scopes() -> set[str]:
    """Scopes on the saved token (empty if unknown)."""
    if not TOKEN_FILE.exists():
        return set()
    tok = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    return {s.strip() for s in str(tok.get("scope", "")).split(",") if s.strip()}


def _get(path: str, fields: list[str]) -> dict:
    r = requests.get(f"{API}{path}", params={"fields": ",".join(fields)}, timeout=30,
                     headers={"Authorization": f"Bearer {access_token()}"})
    data = r.json() if r.content else {}
    err = data.get("error") or {}
    if r.status_code != 200 or err.get("code") not in (None, "ok"):
        raise TikTokError(f"{path}: {err.get('code')} {err.get('message')} (log_id {err.get('log_id')})")
    return data.get("data") or {}


USER_FIELDS = ["open_id", "display_name", "follower_count", "following_count", "likes_count", "video_count"]
VIDEO_FIELDS = ["id", "title", "video_description", "create_time", "duration", "share_url",
                "view_count", "like_count", "comment_count", "share_count"]


def user_info() -> dict:
    """GET /user/info/ (counts need user.info.stats)."""
    return _get("/user/info/", USER_FIELDS).get("user") or {}


def list_videos(limit: int = 100) -> list[dict]:
    """POST /video/list/ (scope video.list), newest first, up to `limit` videos."""
    out: list[dict] = []
    cursor = None
    while len(out) < limit:
        body = {"max_count": min(20, limit - len(out))}
        if cursor is not None:
            body["cursor"] = cursor
        r = requests.post(f"{API}/video/list/", params={"fields": ",".join(VIDEO_FIELDS)}, json=body, timeout=30,
                          headers={"Authorization": f"Bearer {access_token()}",
                                   "Content-Type": "application/json; charset=UTF-8"})
        data = r.json() if r.content else {}
        err = data.get("error") or {}
        if r.status_code != 200 or err.get("code") not in (None, "ok"):
            raise TikTokError(f"/video/list/: {err.get('code')} {err.get('message')} (log_id {err.get('log_id')})")
        page = data.get("data") or {}
        out += page.get("videos") or []
        if not page.get("has_more"):
            break
        cursor = page.get("cursor")
    return out


def creator_info() -> dict:
    return _api("/post/publish/creator_info/query/")


def _upload(upload_url: str, path: Path, size: int, chunk: int, count: int) -> None:
    with open(path, "rb") as fh:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1
            part = fh.read(end - start + 1)
            for attempt in range(3):
                r = requests.put(upload_url, data=part, timeout=300, headers={
                    "Content-Type": "video/mp4", "Content-Length": str(len(part)),
                    "Content-Range": f"bytes {start}-{end}/{size}"})
                if r.status_code in (201, 206):
                    break
                if r.status_code < 500 or attempt == 2:
                    raise TikTokError(f"Upload chunk {i + 1}/{count} failed: HTTP {r.status_code} {r.text[:200]}")
                time.sleep(5)


def post_video(path: Path, caption: str, cfg: dict) -> dict:
    """Upload one MP4. cfg: mode (direct|inbox), privacy, disableComment/Duet/Stitch, isAigc."""
    size = path.stat().st_size
    if size <= SINGLE_CHUNK_MAX:
        chunk, count = size, 1
    else:
        chunk, count = CHUNK, size // CHUNK
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    mode = cfg.get("mode", "direct")
    if mode == "inbox":
        data = _api("/post/publish/inbox/video/init/", {"source_info": source})
    else:
        info = creator_info()
        privacy = cfg.get("privacy") or "SELF_ONLY"
        if privacy not in info.get("privacy_level_options", []):
            raise TikTokError(f"Privacy '{privacy}' not allowed now; options: {info.get('privacy_level_options')}")
        data = _api("/post/publish/video/init/", {
            "post_info": {
                "title": caption[:2200],
                "privacy_level": privacy,
                "disable_comment": bool(cfg.get("disableComment")) or bool(info.get("comment_disabled")),
                "disable_duet": bool(cfg.get("disableDuet", True)) or bool(info.get("duet_disabled")),
                "disable_stitch": bool(cfg.get("disableStitch", True)) or bool(info.get("stitch_disabled")),
                "is_aigc": bool(cfg.get("isAigc", False)),
            },
            "source_info": source,
        })
    _upload(data["upload_url"], path, size, chunk, count)
    return {"publish_id": data["publish_id"], "mode": mode}


def wait_status(publish_id: str, timeout_s: int = 900) -> dict:
    """Poll until TikTok finishes processing (PUBLISH_COMPLETE / SEND_TO_USER_INBOX / FAILED)."""
    end = time.time() + timeout_s
    last: dict = {}
    while time.time() < end:
        last = _api("/post/publish/status/fetch/", {"publish_id": publish_id})
        if last.get("status") in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX", "FAILED"):
            return last
        time.sleep(15)
    return last
