"""Daily TikTok numbers -> data/stats.json (read by the daily brief).

Keeps one snapshot per Cairo day (a re-run the same day replaces it) and the last
HISTORY_DAYS days, plus the change since the previous snapshot. Never raises: a
problem is written into the file's "error" field and printed as a warning.

A/B tests: each video posted during a test gets "experiment" and "variant" (matched to
the post history in data/autopost_state.json), and latest.experiments compares the
variants on videos at least MATURE_HOURS old, when their views have mostly settled.
"""
from __future__ import annotations

import json
import os
import re
import statistics
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import DATA_DIR

from autopost import tiktok

STATS_FILE = DATA_DIR / "stats.json"
STATE_FILE = DATA_DIR / "autopost_state.json"
MATURE_HOURS = 48
MATCH_MINUTES = 30   # a post's history time is a few minutes after TikTok's create_time
CAIRO = ZoneInfo("Africa/Cairo")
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


def _posts() -> list[dict]:
    """Posts made during a test, from the autopost state history."""
    try:
        hist = json.loads(STATE_FILE.read_text(encoding="utf-8")).get("history") or []
    except (FileNotFoundError, ValueError):
        return []
    return [h for h in hist if h.get("experiment") and h.get("variant") and h.get("status") != "SKIPPED"]


def _epoch(at: str) -> float | None:
    try:
        t = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return None
    return (t if t.tzinfo else t.replace(tzinfo=CAIRO)).timestamp()  # runs keep TZ=Africa/Cairo


def tag_variants(videos: list[dict], posts: list[dict]) -> None:
    """Mark each test video with its experiment and variant: by the video id in the post's
    link, else by the closest post time within MATCH_MINUTES."""
    by_id = {v["id"]: v for v in videos}
    free = []
    for p in posts:
        m = re.search(r"/video/(\d+)", p.get("url") or "")
        if m and m.group(1) in by_id:
            by_id[m.group(1)].update(experiment=p["experiment"], variant=p["variant"])
        else:
            free.append(p)
    for p in free:
        at = _epoch(p.get("at", ""))
        if at is None:
            continue
        cands = [v for v in videos if "variant" not in v and isinstance(v.get("create_time"), (int, float))
                 and abs(at - v["create_time"]) <= MATCH_MINUTES * 60]
        if cands:
            best = min(cands, key=lambda v: abs(at - v["create_time"]))
            best.update(experiment=p["experiment"], variant=p["variant"])


def compare(videos: list[dict], now: float) -> dict:
    """Per experiment and variant: videos posted, how many are MATURE_HOURS old, and for
    those the median and mean views and likes per 100 views."""
    out: dict = {}
    for v in videos:
        if not v.get("variant"):
            continue
        row = out.setdefault(v["experiment"], {}).setdefault(
            v["variant"], {"videos": 0, "mature": 0, "_views": [], "_likes": 0})
        row["videos"] += 1
        if isinstance(v.get("create_time"), (int, float)) and now - v["create_time"] >= MATURE_HOURS * 3600:
            row["mature"] += 1
            row["_views"].append(v.get("view_count") or 0)
            row["_likes"] += v.get("like_count") or 0
    for exp in out.values():
        for row in exp.values():
            views, likes = row.pop("_views"), row.pop("_likes")
            row["medianViews"] = statistics.median(views) if views else None
            row["meanViews"] = round(sum(views) / len(views), 1) if views else None
            row["likesPer100Views"] = round(100 * likes / sum(views), 1) if sum(views) else None
    return out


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
    tag_variants(snap["videos"], _posts())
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
        data["latest"] = {**snap, "change": _change(snap, prev),
                          "experiments": compare(snap["videos"], datetime.now(timezone.utc).timestamp())}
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
