"""Daily TikTok numbers -> data/stats.json (read by the daily brief).

Keeps one snapshot per Cairo day (a re-run the same day replaces it) and the last
HISTORY_DAYS days, plus the change since the previous snapshot. Never raises: a
problem is written into the file's "error" field and printed as a warning.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import DATA_DIR

from autopost import tiktok

STATS_FILE = DATA_DIR / "stats.json"
HISTORY_DAYS = 30
MAX_VIDEOS = 100
NEEDED = {"user.info.stats", "video.list"}
NUMS = ("view_count", "like_count", "comment_count", "share_count")
USER_NUMS = ("follower_count", "following_count", "likes_count", "video_count")


def _load() -> dict:
    try:
        return json.loads(STATS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _warn(msg: str) -> None:
    print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "WARNING: ") + msg)


def _video(v: dict) -> dict:
    out = {"id": str(v.get("id", "")), "title": v.get("title") or (v.get("video_description") or "")[:120],
           "create_time": v.get("create_time"), "duration": v.get("duration"), "url": v.get("share_url")}
    out.update({k: v.get(k) for k in NUMS})
    return out


def _change(cur: dict, prev: dict | None) -> dict | None:
    if not prev:
        return None
    pu, cu = prev.get("user") or {}, cur.get("user") or {}
    user = {k: cu[k] - pu[k] for k in USER_NUMS if isinstance(cu.get(k), int) and isinstance(pu.get(k), int)}
    before = {v["id"]: v for v in prev.get("videos") or []}
    videos = []
    for v in cur.get("videos") or []:
        old = before.get(v["id"])
        if old is None:
            videos.append({"id": v["id"], "title": v["title"], "new": True, **{k: v.get(k) for k in NUMS}})
        else:
            d = {k: v[k] - old[k] for k in NUMS if isinstance(v.get(k), int) and isinstance(old.get(k), int)}
            if any(d.values()):
                videos.append({"id": v["id"], "title": v["title"], **d})
    return {"since": prev.get("taken_at"), "user": user, "videos": videos}


def snapshot() -> dict:
    now = datetime.now(timezone.utc)
    snap: dict = {"date": now.astimezone(ZoneInfo("Africa/Cairo")).date().isoformat(),
                  "taken_at": now.isoformat(timespec="seconds"), "user": None, "videos": [], "errors": []}
    granted = tiktok.granted_scopes()
    missing = sorted(NEEDED - granted) if granted else []
    if missing:
        snap["errors"].append(f"Token lacks {', '.join(missing)}: run the TikTok login workflow again.")
    try:
        snap["user"] = tiktok.user_info()
    except Exception as e:  # noqa: BLE001 - stats must never break a run
        snap["errors"].append(f"user/info: {e}")
    try:
        snap["videos"] = [_video(v) for v in tiktok.list_videos(MAX_VIDEOS)]
    except Exception as e:  # noqa: BLE001
        snap["errors"].append(f"video/list: {e}")
    if not snap["videos"] and not any(e.startswith("video/list") for e in snap["errors"]):
        snap["note"] = ("video/list returned no videos. It lists public videos, so private (SELF_ONLY) "
                        "posts may not appear until the app is audited.")
    return snap


def main() -> int:
    data = _load()
    snap = snapshot()
    history = data.get("history") or []
    if snap["user"] is not None or snap["videos"]:  # a failed day keeps the last good numbers
        history = [h for h in history if h.get("date") != snap["date"]]
        prev = history[-1] if history else None
        history.append(snap)
        history = history[-HISTORY_DAYS:]
        data["latest"] = {**snap, "change": _change(snap, prev)}
    data["history"] = history
    data["updated_at"] = snap["taken_at"]
    data["error"] = "; ".join(snap["errors"]) or None
    data["note"] = snap.get("note")
    STATS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for e in snap["errors"]:
        _warn(e)
    u = snap["user"] or {}
    print(f"Stats {snap['date']}: followers {u.get('follower_count')}, likes {u.get('likes_count')}, "
          f"{len(snap['videos'])} videos listed -> {STATS_FILE}")
    return 0
