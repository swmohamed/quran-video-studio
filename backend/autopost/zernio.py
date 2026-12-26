"""Post to TikTok through Zernio (zernio.com, formerly Late).

TikTok only lets an app it has not audited post to private accounts, so public posts go
through Zernio's own audited TikTok app instead. Connect TikTok once on zernio.com, then
set the ZERNIO_API_KEY secret. Docs: https://docs.zernio.com/platforms/tiktok
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import requests

API = "https://zernio.com/api/v1"


class ZernioError(RuntimeError):
    pass


def _key() -> str:
    key = os.environ.get("ZERNIO_API_KEY", "")
    if not key:
        raise ZernioError("Set the ZERNIO_API_KEY secret (zernio.com -> API keys).")
    return key


def _call(method: str, path: str, body: dict | None = None, params: dict | None = None) -> tuple[int, dict]:
    r = requests.request(method, f"{API}{path}", json=body, params=params, timeout=180,
                         headers={"Authorization": f"Bearer {_key()}"})
    try:
        data = r.json() if r.content else {}
    except ValueError:
        data = {"error": r.text[:300]}
    return r.status_code, data


def _err(code: int, data: dict) -> str:
    msg = data.get("error") or data.get("message") or data
    if isinstance(msg, dict):
        msg = msg.get("message") or msg.get("code") or msg
    return f"{code} {msg}"


def handle(name: str) -> str:
    """A TikTok username as typed or pasted (@name, or a link to the profile) -> name, in lower case."""
    name = (name or "").strip()
    if "/@" in name:
        name = re.split(r"[/?#]", name.split("/@", 1)[1])[0]
    return name.lstrip("@").strip().lower()


def tiktok_account(username: str = "") -> dict:
    """The connected TikTok account with this username, never another one in its place.
    With no username: ZERNIO_TIKTOK_ACCOUNT_ID, else the only account connected."""
    want = handle(username)
    fixed = os.environ.get("ZERNIO_TIKTOK_ACCOUNT_ID", "").strip()
    if fixed and not want:
        return {"_id": fixed}
    code, data = _call("GET", "/accounts", params={"platform": "tiktok"})
    if code != 200:
        raise ZernioError(f"Listing accounts failed: {_err(code, data)}")
    accounts = [a for a in data.get("accounts", []) if a.get("platform", "tiktok") == "tiktok"]
    if not accounts:
        raise ZernioError("No TikTok account is connected on zernio.com.")
    names = ", ".join(str(a.get("username")) for a in accounts)
    if want:
        accounts = [a for a in accounts if want in (handle(a.get("username")), handle(a.get("profileUrl")))]
        if not accounts:
            raise ZernioError(f"TikTok account @{want} is not connected on zernio.com (connected: {names}).")
    elif len(accounts) > 1:
        raise ZernioError(f"Several TikTok accounts are connected on zernio.com ({names}): "
                          'set "zernio": {"username": "..."} in the autopost config.')
    acc = accounts[0]
    if acc.get("needsReconnection") or acc.get("isActive") is False:
        raise ZernioError(f"TikTok account {acc.get('username')} needs reconnecting on zernio.com.")
    return acc


def upload(path: Path) -> str:
    """Presign, PUT the file to storage, return the public URL for mediaItems."""
    size = path.stat().st_size
    code, data = _call("POST", "/media/presign",
                       {"filename": path.name, "contentType": "video/mp4", "size": size})
    if code != 200 or "uploadUrl" not in data:
        raise ZernioError(f"Upload URL request failed: {_err(code, data)}")
    with path.open("rb") as fh:  # no Authorization header: this goes to storage, not the API
        r = requests.put(data["uploadUrl"], data=fh, timeout=600,
                         headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
    if r.status_code not in (200, 201):
        raise ZernioError(f"Video upload failed: {r.status_code} {r.text[:200]}")
    return data["publicUrl"]


def post_video(path: Path, caption: str, cfg: dict) -> dict:
    """Upload and publish now. cfg: privacy, allowComment, allowDuet, allowStitch, username, coverMs.
    Returns {"publishId", "status", "url"}; a duplicate of an earlier post counts as done."""
    acc = tiktok_account(cfg.get("username", ""))
    url = upload(path)
    body = {
        "content": caption[:2200],
        "mediaItems": [{"type": "video", "url": url}],
        "platforms": [{"platform": "tiktok", "accountId": acc["_id"]}],
        "tiktokSettings": {
            "privacy_level": cfg.get("privacy") or "PUBLIC_TO_EVERYONE",
            "allow_comment": bool(cfg.get("allowComment", True)),
            "allow_duet": bool(cfg.get("allowDuet", False)),
            "allow_stitch": bool(cfg.get("allowStitch", False)),
            "content_preview_confirmed": True,
            "express_consent_given": True,
        },
        "publishNow": True,
    }
    if cfg.get("coverMs"):  # which moment of the video is its cover on the profile
        body["tiktokSettings"]["video_cover_timestamp_ms"] = int(cfg["coverMs"])
    code, data = _call("POST", "/posts", body)
    if code == 409 and data.get("existingPostId"):  # a retry after a run that died mid-way
        return {"publishId": data["existingPostId"], "status": "ALREADY_POSTED", "url": ""}
    post = data.get("post") or {}
    status = post.get("status") or ""
    results = data.get("platformResults") or []
    if code not in (200, 201) or status in ("failed", "partial"):
        reason = "; ".join(str(r.get("error")) for r in results if r.get("error")) or _err(code, data)
        raise ZernioError(f"Zernio post failed: {reason}")
    plat = next((p for p in post.get("platforms", []) if p.get("platform") == "tiktok"), {})
    return {"publishId": post.get("_id", ""), "status": plat.get("status") or status or "published",
            "url": data.get("platformPostUrl") or plat.get("platformPostUrl") or ""}


def wait_url(post_id: str, timeout_s: float = 600, every: float = 20) -> dict:
    """Poll GET /v1/posts/{id} until TikTok gives the video's link or fails.
    Returns {"status", "url", "error"}; url stays "" if it isn't ready in time
    (TikTok can take long; Zernio fills it in later)."""
    end = time.monotonic() + timeout_s
    last = {"status": "", "url": "", "error": ""}
    while True:
        try:
            code, data = _call("GET", f"/posts/{post_id}")
        except requests.RequestException as exc:
            code, data = 0, {"error": str(exc)}
        if code == 200:
            post = data.get("post") or {}
            plat = next((p for p in post.get("platforms", []) if p.get("platform") == "tiktok"), {})
            last = {"status": plat.get("status") or post.get("status") or "",
                    "url": plat.get("platformPostUrl") or "",
                    "error": plat.get("errorMessage") or ""}
            if last["url"] or last["status"] in ("failed", "cancelled"):
                return last
        if time.monotonic() + every > end:
            return last
        time.sleep(every)
