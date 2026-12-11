"""One scheduled run: pick next ayat, today's reciter, verse-matched backgrounds,
render, post to TikTok, record state so nothing repeats.

Config: data/autopost.json (copy data/autopost.example.json). State: data/autopost_state.json.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import time
from pathlib import Path

from app.core.config import DATA_DIR, OUTPUT_DIR, PLATFORM_PRESETS, ROOT
from app.models.schemas import BackgroundClip, BackgroundSettings, RenderRequest
from app.renderer import jobs
from app.services import ayah_visuals, quran as qsvc, reciters as recsvc, stock as stocksvc
from app.api.routes import preview_duration
from autopost import telegram, tiktok

CONFIG_FILE = DATA_DIR / "autopost.json"
STATE_FILE = DATA_DIR / "autopost_state.json"
DEFAULTS: dict = {
    "reciters": [],              # empty = every reciter in data/reciters.json, one per day
    "start": {"surah": 1, "ayah": 1},
    "maxSeconds": 60, "maxAyahs": 10,
    "translation": "en-sahih", "platform": "tiktok", "resolution": "fhd", "quality": "social",
    "useAiVisuals": False, "fallbackBackground": "night-sky",
    "caption": "سورة {surahAr} ({surahEn}) - الآيات {fromAyah}-{toAyah}\nبصوت القارئ {reciterAr}\n#quran #القرآن_الكريم #قرآن #تلاوة",
    "mode": "approval",          # approval = Telegram Post/Skip first; auto = post straight away
    "approvalWaitMinutes": 200,  # how long one run waits for your answer (next run keeps waiting)
    "tiktok": {"mode": "direct", "privacy": "SELF_ONLY", "disableComment": False,
               "disableDuet": True, "disableStitch": True},
}
log = logging.getLogger("autopost")


def _load(path: Path, default: dict) -> dict:
    try:
        return {**default, **json.loads(path.read_text(encoding="utf-8"))}
    except FileNotFoundError:
        return dict(default)


def _save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def reciter_for_today(cfg: dict) -> dict:
    ids = cfg["reciters"] or [r["id"] for r in recsvc.list_reciters()]
    rid = ids[dt.date.today().toordinal() % len(ids)]
    return {**recsvc.get_reciter(rid), "id": rid}


def _ayah_durations(surah: int, start: int, end: int, reciter: str) -> list[tuple[int, float]]:
    info = preview_duration(surah, start, end, reciter)
    segs, total = info["segments"], float(info["duration"])
    out = []
    for i, s in enumerate(segs):
        d = s.get("duration") or ((segs[i + 1]["at"] if i + 1 < len(segs) else total) - s["at"])
        out.append((int(s["ayah"]), float(d)))
    return out


def next_range(cursor: dict, cfg: dict, reciter: str) -> tuple[int, int, int, list[tuple[int, float]]]:
    surah, ayah = int(cursor["surah"]), int(cursor["ayah"])
    count = qsvc.get_surah(surah)["ayahCount"]
    end = min(count, ayah + int(cfg["maxAyahs"]) - 1)
    picked, acc = [], 0.0
    for a, d in _ayah_durations(surah, ayah, end, reciter):
        if picked and acc + d > float(cfg["maxSeconds"]):
            break
        picked.append((a, d))
        acc += d
    return surah, picked[0][0], picked[-1][0], picked


def _advance(surah: int, last: int) -> dict:
    if last < qsvc.get_surah(surah)["ayahCount"]:
        return {"surah": surah, "ayah": last + 1}
    return {"surah": surah % 114 + 1, "ayah": 1}


def build_background(surah: int, a0: int, a1: int, durs: list[tuple[int, float]],
                     cfg: dict, used: list[str]) -> tuple[BackgroundSettings, list[str], list[str]]:
    """One stock clip per ayah, chosen from that ayah's translation wording (existing smart match)."""
    total = sum(d for _, d in durs)
    orient = PLATFORM_PRESETS[cfg["platform"]]["orientation"]
    clips, keys, credits = [], [], []
    try:
        res = ayah_visuals.suggest_visuals(
            surah, a0, a1, cfg["translation"], orient, total, used,
            [{"ayah": a, "duration": d} for a, d in durs], None, bool(cfg["useAiVisuals"]))
        dmap = dict(durs)
        for slot in res["slots"]:
            item = slot.get("item")
            if not item:
                continue
            entry = stocksvc.download(item["provider"], item["id"], item["url"], "video", item.get("name"))
            src = float(entry.get("duration") or 0)
            need = dmap.get(slot["ayah"], 0) + 0.5  # small overlap for the crossfade
            clips.append(BackgroundClip(id=f"a{slot['ayah']}", sourceId=entry["id"], trimStart=0,
                                        trimEnd=round(min(src, need), 2) if src else 0))
            keys.append(f"{item['provider']}:{item['id']}")
            credits.append(f"{item['provider'].capitalize()} / {item.get('author') or 'unknown'}")
        log.info("Visual themes: %s", ", ".join(f"{s['ayah']}:{s['theme']}" for s in res["slots"]))
    except Exception as exc:  # no stock keys / network: fall back, never skip the post
        log.warning("Visual match failed (%s); using fallback background.", exc)
    bg = BackgroundSettings(id=cfg["fallbackBackground"], clips=clips, crossfade=True)
    return bg, keys, credits


def render(req: RenderRequest) -> tuple[Path, Path | None]:
    job = jobs.create_job(req)
    while job.state in ("queued", "running"):
        time.sleep(3)
    if job.state != "succeeded":
        raise RuntimeError(f"Render {job.state}: {job.error}")
    light = job.result.get("lightFilename")
    return ROOT / job.result["path"], (OUTPUT_DIR / light if light else None)


def _approve(job: dict, state: dict, cfg: dict) -> str | None:
    """Approval mode: send once, then wait for Post / Skip. Returns 'post', 'skip' or None."""
    key = Path(job["file"]).stem[-40:]
    if not job.get("sentToTelegram"):
        text = (f"فيديو جديد جاهز\nسورة {job['surahAr']} - الآيات {job['fromAyah']} إلى {job['toAyah']}"
                f"\nالقارئ: {job['reciterAr']}\n\nوصف TikTok:\n{job['caption']}")
        telegram.send_for_approval(Path(job.get("preview") or job["file"]), text, key)
        job["sentToTelegram"] = True
        _save_state(state)
    decision = telegram.wait_decision(key, state, int(cfg["approvalWaitMinutes"]) * 60)
    _save_state(state)
    return decision


def _finish(state: dict, job: dict, entry: dict) -> None:
    state["history"].append({**{k: job[k] for k in ("surah", "fromAyah", "toAyah", "reciter", "file")},
                             **entry, "at": dt.datetime.now().isoformat(timespec="seconds")})
    state["cursor"], state["pending"] = job["next"], None
    _save_state(state)


def main(dry_run: bool = False) -> int:
    OUTPUT_DIR.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(OUTPUT_DIR / "autopost.log", encoding="utf-8")])
    cfg = _load(CONFIG_FILE, DEFAULTS)
    cfg["tiktok"] = {**DEFAULTS["tiktok"], **cfg.get("tiktok", {})}
    state = _load(STATE_FILE, {"cursor": cfg["start"], "pending": None, "history": [], "usedBackgrounds": []})
    try:
        job = state.get("pending")
        if not job or not Path(job["file"]).exists():  # retry a failed post before making a new video
            rec = reciter_for_today(cfg)
            surah, a0, a1, durs = next_range(state["cursor"], cfg, rec["id"])
            log.info("Next: surah %s ayat %s-%s, reciter %s", surah, a0, a1, rec["id"])
            bg, keys, credits = build_background(surah, a0, a1, durs, cfg, state["usedBackgrounds"])
            req = RenderRequest(surah=surah, fromAyah=a0, toAyah=a1, reciter=rec["id"],
                                translation=cfg["translation"], platform=cfg["platform"],
                                resolution=cfg["resolution"], quality=cfg["quality"], background=bg,
                                withLight=cfg["mode"] == "approval")
            path, preview = render(req)
            meta = qsvc.get_surah(surah)
            caption = cfg["caption"].format(
                surahAr=meta.get("arabicName", ""), surahEn=meta.get("englishName", ""), surah=surah,
                fromAyah=a0, toAyah=a1, reciter=rec.get("name", rec["id"]),
                reciterAr=rec.get("arabicName") or rec.get("name", rec["id"]),
                credits=", ".join(dict.fromkeys(credits)))
            job = {"file": str(path), "preview": str(preview) if preview else None, "caption": caption,
                   "surahAr": meta.get("arabicName", ""), "reciterAr": rec.get("arabicName") or rec["id"], "surah": surah, "fromAyah": a0, "toAyah": a1,
                   "reciter": rec["id"], "backgrounds": keys, "next": _advance(surah, a1)}
            state["pending"] = job
            state["usedBackgrounds"] = (state["usedBackgrounds"] + keys)[-200:]
            _save_state(state)
            log.info("Rendered %s", path)
        if dry_run:
            log.info("Dry run: not posting. Caption:\n%s", job["caption"])
            return 0
        if cfg["mode"] == "approval":
            decision = _approve(job, state, cfg)
            if decision is None:
                log.info("No answer yet; the next run keeps waiting for this video.")
                return 0
            if decision == "skip":
                log.info("Skipped by you; moving on to the next ayat.")
                _finish(state, job, {"status": "SKIPPED"})
                return 0
        res = tiktok.post_video(Path(job["file"]), job["caption"], cfg["tiktok"])
        status = tiktok.wait_status(res["publish_id"])
        log.info("TikTok %s: %s", res["publish_id"], status)
        if status.get("status") == "FAILED":
            raise RuntimeError(f"TikTok processing failed: {status.get('fail_reason')}")
        _finish(state, job, {"publishId": res["publish_id"], "status": status.get("status")})
        if cfg["mode"] == "approval":
            telegram.notify(f"Sent to TikTok: {status.get('status')} ({job['surahAr']} {job['fromAyah']}-{job['toAyah']})")
        return 0
    except Exception as exc:
        log.exception("Autopost run failed; the next run retries.")
        if cfg.get("mode") == "approval":
            try:
                telegram.notify(f"Autopost failed: {exc}")
            except Exception:
                pass
        return 1
