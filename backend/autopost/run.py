"""One scheduled run: pick next ayat, today's reciter, verse-matched backgrounds,
render, post to TikTok, record state so nothing repeats.

Config: data/autopost.json (copy data/autopost.example.json). State: data/autopost_state.json.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import os
import time
import unicodedata
from pathlib import Path

from app.core.config import DATA_DIR, OUTPUT_DIR, PLATFORM_PRESETS, ROOT, rel_to_root
from app.models.schemas import BackgroundClip, BackgroundSettings, RenderRequest, TextSettings
from app.renderer import jobs, phrases
from app.services.backgrounds import resolve_background
from app.services import ayah_visuals, quran as qsvc, reciters as recsvc, stock as stocksvc
from app.api.routes import preview_duration
from autopost import footage, passages as passlib, telegram, tiktok, zernio

CONFIG_FILE = Path(os.environ.get("AUTOPOST_CONFIG") or DATA_DIR / "autopost.json")
STATE_FILE = DATA_DIR / "autopost_state.json"
DEFAULTS: dict = {
    "reciters": [],              # empty = every reciter in data/reciters.json, one per day
    # popular = well-known passages from data/passages.json, shuffled, none repeated within
    # minRepeatDays, with Friday / night / Ramadan / Hajj picks; order = go through the mushaf from "start"
    "selection": "popular",
    "passagesFile": "",          # empty = data/passages.json
    "minRepeatDays": 30,
    "passageMaxSeconds": 75,     # passages are sized for about 50 s; room for slower reciters
    # Clip length: a passage longer than clipMaxSeconds is cut at the whole ayah that lands
    # closest to clipTargetSeconds; the next time that passage comes up it carries on from
    # there. A whole short surah, or a single long ayah, is never cut. 0 = off (whole passage).
    "clipTargetSeconds": 20, "clipMaxSeconds": 30,
    "hijriOffsetDays": 0,        # set to 1 or -1 if Ramadan / Dhul Hijjah start a day off locally
    "start": {"surah": 1, "ayah": 1},
    "maxSeconds": 60, "maxAyahs": 10,
    "translation": "en-sahih", "platform": "tiktok", "resolution": "fhd", "quality": "social",
    "useAiVisuals": False, "fallbackBackground": "night-sky",
    # Only use stock clips already in the video's shape and at least this big
    # (no wide clip cropped and enlarged). [] = any clip, as before.
    "minClipSize": [1080, 1920],
    # Cut the quiet before the reciter's first word, so the voice starts with the
    # first verse, which is on screen from frame 0. False = keep the head as recorded.
    "trimLeadSilence": True,
    # {opening} = the first words of the verse itself (videos whose caption opened with the
    # verse got about four times the views); {comment} = one line from commentPrompts, in turn.
    "caption": "{opening}\nسورة {surahAr} ({surahEn}) - الآيات {fromAyah}-{toAyah}\nبصوت القارئ {reciterAr}\n{comment}\n#quran #القرآن_الكريم #قرآن #تلاوة #islamic_video #fyp",
    "openingMaxWords": 12,
    "commentPrompts": ["اكتب في التعليقات: سبحان الله", "اكتب في التعليقات: الحمد لله",
                       "اكتب في التعليقات: لا إله إلا الله", "اكتب في التعليقات: أستغفر الله",
                       "اكتب في التعليقات: اللهم صل وسلم على نبينا محمد",
                       "اكتب في التعليقات: اللهم اجعل القرآن ربيع قلوبنا"],
    # A/B test: posts take turns through the variants (A, B, A, B ...); a variant changes
    # only what it lists. Every post records its variant in the state history, and the
    # daily stats file compares the variants. None = no test, every post looks the same.
    # One variant = every post uses it and is still tagged with it, so the stats keep
    # comparing it with the posts of a variant that was dropped.
    # A variant can set "background": "night" (dark night street footage, see nightQueries)
    # and "config": {...}, any of the settings here for that variant's videos only
    # ("style" is merged key by key). "fallback": the name of the variant to use, and to
    # record, when no clip is good enough for this one. Example:
    # {"id": "look-1", "variants": [{"name": "current"},
    #   {"name": "night", "background": "night",
    #    "config": {"platform": "tiktok-landscape", "translation": "none", "introFadeMs": 1000}}]}
    "experiment": None,
    # Stock searches for "background": "night", tried in turn (one wide clip per video).
    "nightQueries": ["snowy city street at night", "walking city street at night",
                     "rainy street at night", "quiet street night lights", "snow falling street night",
                     "night city walk"],
    # How many of the found clips to download and compare (sharpness, grain, brightness, whether
    # it opens on black) before choosing one. 1 = take the first from its listing alone.
    "clipCandidates": 1,
    # Show each ayah a few words at a time in step with the reciter (needs "translation": "none"
    # and a reciter with official word timestamps; others keep whole ayat on screen).
    "phraseText": False,
    "fadeMs": 280,               # how long one verse text takes to give way to the next
    # Open on a black screen and fade the picture in over this many ms (0 = off).
    "introFadeMs": 0,
    # Hold the black screen this many ms before that fade starts (0 = fade at once).
    "introBlackMs": 0,
    "mode": "approval",          # approval = Telegram Post/Skip first; auto = post straight away
    "approvalWaitMinutes": 200,  # how long one run waits for your answer (0 = just check; next run keeps waiting)
    "deleteAfterPost": False,
    # Text style: no dark box behind the text (the footage shows fully); a soft
    # outline keeps it readable. darkOverlay/brightness lightly tone the footage.
    # Noto Naskh places the harakat correctly; the bundled Amiri 1.002 shifts them
    # onto the wrong letters. Inter keeps the English clean on a phone.
    # blur: a Gaussian blur on the footage (px), 0 = off. It made the picture soft,
    # so the footage is now cleaned instead: denoise (1-10) takes out the grain that
    # TikTok's re-encode turns into blocks, then sharpen (0-100) brings the edges back.
    "style": {"textBox": False, "outline": True, "darkOverlay": 18, "brightness": 95, "blur": 0,
              "denoise": 6, "sharpen": 15,
              "arabicFont": "notonaskh", "arabicSize": 76,
              "translationFont": "inter", "translationSize": 38, "translationLineHeight": 1.45,
              "translationColor": "#ffffff"},
    # zernio = publish through zernio.com (public posts work before TikTok audits our app);
    # tiktok = TikTok's own Content Posting API with our app (private only until audited).
    "poster": "zernio",
    "zernio": {"privacy": "PUBLIC_TO_EVERYONE", "allowComment": True, "allowDuet": False,
               "allowStitch": False, "username": "",
               "linkWaitMinutes": 10},  # how long to wait for the TikTok link for the Telegram note
    # A second TikTok account connected on zernio.com: every run also makes a video for it,
    # from another passage. "" = off. Needs "mode": "auto" and "zernio": {"username"} set.
    "secondUsername": "",
    "tiktok": {"mode": "direct", "privacy": "SELF_ONLY", "disableComment": False,
               "disableDuet": True, "disableStitch": True},
}
log = logging.getLogger("autopost")


def _load(path: Path, default: dict) -> dict:
    try:
        return {**default, **json.loads(path.read_text(encoding="utf-8"))}
    except FileNotFoundError:
        return dict(default)


def _state_file(account: str = "") -> Path:
    """Each account has its own state, so passages, looks and failed posts never mix;
    stats.py reads only the main account's."""
    return STATE_FILE.with_name(f"{STATE_FILE.stem}-{account}.json") if account else STATE_FILE


def _save_state(state: dict) -> None:
    _state_file(state.get("account", "")).write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _posted_by(account: str) -> dict:
    """What that account used lately, so the other one posts something else."""
    try:
        st = _load(_state_file(account), {})
    except ValueError:
        return {}
    return {"passages": (st.get("passages") or {}).get("lastUsed") or {},
            "backgrounds": (st.get("usedBackgrounds") or [])[-60:]}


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
    return _fit(surah, ayah, end, reciter, float(cfg["maxSeconds"]))


def _fit(surah: int, ayah: int, end: int, reciter: str, limit: float,
         target: float = 0, cap: float = 0) -> tuple[int, int, int, list[tuple[int, float]]]:
    """Ayat from ayah to end, cut at the last whole ayah that fits in limit seconds,
    then (with a target) brought near target seconds by near_target."""
    picked, acc = [], 0.0
    for a, d in _ayah_durations(surah, ayah, end, reciter):
        if picked and acc + d > limit:
            break
        picked.append((a, d))
        acc += d
    if target > 0:
        picked = near_target(picked, target, cap)
    return surah, picked[0][0], picked[-1][0], picked


def near_target(durs: list[tuple[int, float]], target: float, cap: float = 0) -> list[tuple[int, float]]:
    """Keep the ayat as they are when they fit in cap seconds; otherwise cut at the whole
    ayah whose end is closest to target (never past cap, and always at least one ayah)."""
    cap = max(cap, target)
    if sum(d for _, d in durs) <= cap:
        return durs
    best, best_gap, acc = 1, None, 0.0
    for n, (_, d) in enumerate(durs, 1):
        acc += d
        if n > 1 and acc > cap:
            break
        gap = abs(acc - target)
        if best_gap is None or gap < best_gap:
            best, best_gap = n, gap
    return durs[:best]


def _advance(surah: int, last: int) -> dict:
    if last < qsvc.get_surah(surah)["ayahCount"]:
        return {"surah": surah, "ayah": last + 1}
    return {"surah": surah % 114 + 1, "ayah": 1}


def _passages_file(cfg: dict) -> Path:
    f = cfg.get("passagesFile")
    return (ROOT / f) if f else DATA_DIR / "passages.json"


def next_passage(state: dict, cfg: dict, reciter: str) -> tuple[dict, tuple[int, int, int, list[tuple[int, float]]]]:
    pst = state.setdefault("passages", {})
    p = passlib.pick(passlib.load(_passages_file(cfg)), pst, dt.datetime.now(), cfg,
                     others=(cfg.get("otherAccount") or {}).get("passages"))
    surah, count = int(p["surah"]), qsvc.get_surah(int(p["surah"]))["ayahCount"]
    end = min(count, int(p["to"]))
    # A passage cut short last time carries on from the ayah after the cut.
    resume = pst.setdefault("resume", {})
    start = int(resume.get(p["id"], p["from"]))
    if not int(p["from"]) < start <= end:
        start = int(p["from"])
    whole_surah = int(p["from"]) == 1 and end == count
    target = 0 if whole_surah else float(cfg.get("clipTargetSeconds") or 0)
    fit = _fit(surah, start, end, reciter, float(cfg["passageMaxSeconds"]),
               target, float(cfg.get("clipMaxSeconds") or 0))
    if fit[2] < end:
        resume[p["id"]] = fit[2] + 1
    else:
        resume.pop(p["id"], None)
    return p, fit


def build_background(surah: int, a0: int, a1: int, durs: list[tuple[int, float]],
                     cfg: dict, used: list[str]) -> tuple[BackgroundSettings, list[str], list[str]]:
    """One stock clip per ayah, chosen from that ayah's translation wording (existing smart match)."""
    total = sum(d for _, d in durs)
    orient = PLATFORM_PRESETS[cfg["platform"]]["orientation"]
    clips, keys, credits = [], [], []
    min_size = cfg.get("minClipSize") or []
    strict = (ayah_visuals.strict_size(int(min_size[0]), int(min_size[1]))
              if len(min_size) == 2 else contextlib.nullcontext())
    try:
        with strict:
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
            log.info("Clip for ayah %s: %s:%s %sx%s", slot["ayah"], item["provider"], item["id"],
                     item.get("width"), item.get("height"))
            credits.append(f"{item['provider'].capitalize()} / {item.get('author') or 'unknown'}")
        log.info("Visual themes: %s", ", ".join(f"{s['ayah']}:{s['theme']}" for s in res["slots"]))
    except Exception as exc:  # no stock keys / network: fall back, never skip the post
        log.warning("Visual match failed (%s); using fallback background.", exc)
    st = cfg["style"]
    bg = BackgroundSettings(id=_fallback_id(cfg["fallbackBackground"]), clips=clips, crossfade=True,
                            darkOverlay=int(st["darkOverlay"]), brightness=int(st["brightness"]),
                            blur=int(st.get("blur", 0)), denoise=int(st.get("denoise", 0)),
                            sharpen=int(st.get("sharpen", 0)))
    return bg, keys, credits


def _rank_night(items: list[dict], need: float, min_size: list, used: set[str], tall: bool = False) -> list[dict]:
    """Unused clips in the video's own shape, best first: big enough only (when any is), then
    nothing unsuitable in its title, long enough to cover the video, well above the output
    size (4K shrinks to a cleaner, sharper picture), then the closest length."""
    mw, mh = (sorted((int(x) for x in min_size), reverse=not tall) + [0, 0])[:2] if min_size else (0, 0)
    size = lambda i: (int(i.get("width") or 0), int(i.get("height") or 0))  # noqa: E731
    fresh = [i for i in items if f"{i['provider']}:{i['id']}" not in used
             and (size(i)[0] < size(i)[1] if tall else size(i)[0] > size(i)[1])]
    big = [i for i in fresh if size(i)[0] >= mw and size(i)[1] >= mh] or fresh
    dur = lambda i: float(i.get("duration") or 0)  # noqa: E731
    return sorted(big, key=lambda i: (footage.unsuitable(i), dur(i) < need,
                                      size(i)[0] * size(i)[1] < 1.7 * mw * mh, abs(dur(i) - need)))


def _pick_night(items: list[dict], need: float, min_size: list, used: set[str]) -> dict | None:
    """The best unused wide clip, going by its listing alone."""
    return next(iter(_rank_night(items, need, min_size, used)), None)


def _best_clip(items: list[dict], total: float, cfg: dict) -> tuple[dict, dict, dict] | None:
    """Download the first few clips, look at the actual pictures and keep the best one.
    (item, library entry, measurements); measurements is {} when none could be read."""
    preset = PLATFORM_PRESETS[cfg["platform"]]
    pct = float(cfg["style"].get("textPositionPct", 52))
    best = None
    for item in items[:max(1, int(cfg.get("clipCandidates") or 1))]:
        try:
            entry = stocksvc.download(item["provider"], item["id"], item["url"], "video", item.get("name"))
        except Exception as exc:  # one bad file must not cost the post
            log.info("Clip %s:%s not downloaded: %s", item["provider"], item["id"], exc)
            continue
        look = None
        if int(cfg.get("clipCandidates") or 1) > 1:
            look = footage.measure(resolve_background(entry["id"]), total, preset["width"], preset["height"], pct)
            log.info("Clip %s:%s %sx%s: %s", item["provider"], item["id"], item.get("width"), item.get("height"), look)
        if best is None or (look or {}).get("score", -9) > (best[2] or {}).get("score", -9):
            best = (item, entry, look or {})
    return best


def night_background(total: float, cfg: dict, used: list[str]) -> tuple[BackgroundSettings, list[str], list[str]] | None:
    """One stock clip of a calm night scene for the whole video, in the video's own shape.
    The query turns over every post. None if no clip was found."""
    queries = [q for q in cfg.get("nightQueries") or [] if q]
    if not queries:
        return None
    seen = set(used)
    start = int(cfg.get("nightTurn", len(used)))
    tall = PLATFORM_PRESETS[cfg["platform"]]["orientation"] == "portrait"
    floor = cfg.get("minClipSize") or []
    spare = None  # a clip that measured badly, used only if no query gives a better one
    tries = 0
    for n in range(len(queries)):
        q = queries[(start + n) % len(queries)]
        ranked: list[dict] = []
        for provider in ("pexels", "pixabay"):
            try:
                items = stocksvc.search(provider, q, "portrait" if tall else "landscape", "video", audio_duration=total)
            except Exception as exc:  # no key for this provider / network
                log.info("Night clip search %s %r: %s", provider, q, exc)
                continue
            ranked = [i for i in _rank_night(items, total, floor, seen, tall) if not footage.unsuitable(i)]
            if tall and len(floor) == 2:  # never a small clip enlarged to fill the whole screen
                ranked = [i for i in ranked if int(i["width"]) >= min(floor) and int(i["height"]) >= max(floor)]
            if ranked:
                break
        found = _best_clip(ranked, total, cfg) if ranked else None
        if found and float(found[2].get("score", 1)) < 0:  # nearly black, blurry or full of grain
            tries += 1
            if spare is None or found[2]["score"] > spare[0][2]["score"]:
                spare = (found, q)
            found = None
        if not found and tries < 3 and n + 1 < len(queries):
            continue
        if not found:
            if spare is None or tall:  # vertical: the caller has a wide look to fall back on
                return None
            found, q = spare
        item, entry, look = found
        src = float(entry.get("duration") or 0)
        skip = float(look.get("start") or 0)
        if src and src - skip < min(total, src):  # not if it would leave the clip short of the voice
            skip = max(0.0, min(skip, src - total))
        clip = BackgroundClip(id="night", sourceId=entry["id"], trimStart=round(skip, 2),
                              trimEnd=round(min(src, skip + total + 0.5), 2) if src else 0)
        log.info("Night clip %s:%s %sx%s %ss from %.1fs (%r)", item["provider"], item["id"],
                 item.get("width"), item.get("height"), item.get("duration"), skip, q)
        st = cfg["style"]
        # Shrinking a 4K clip already averages its grain away, so it needs half the clean-up.
        denoise = int(st.get("denoise", 0))
        if int(item.get("width") or 0) >= 1.7 * PLATFORM_PRESETS[cfg["platform"]]["width"]:
            denoise = (denoise + 1) // 2
        bg = BackgroundSettings(id=_fallback_id(cfg["fallbackBackground"]), clips=[clip], crossfade=True,
                                darkOverlay=int(st["darkOverlay"]), brightness=int(st["brightness"]),
                                blur=int(st.get("blur", 0)), denoise=denoise, sharpen=int(st.get("sharpen", 0)))
        return bg, [f"{item['provider']}:{item['id']}"], [f"{item['provider'].capitalize()} / {item.get('author') or 'unknown'}"]
    return None


def pick_variant(state: dict, cfg: dict) -> dict | None:
    """The next variant of the running test, by turns over the posts already made in it."""
    exp = cfg.get("experiment") or {}
    variants = [v for v in exp.get("variants") or [] if v.get("name")]
    if not exp.get("id") or not variants:
        return None
    done = sum(1 for h in state.get("history", [])
               if h.get("experiment") == exp["id"] and h.get("status") != "SKIPPED")
    # "turn" goes up once every variant has posted, so the posts being compared use the same
    # kind of footage (see nightQueries).
    return {**variants[done % len(variants)], "experiment": exp["id"], "turn": done // len(variants)}


def variant_config(cfg: dict, variant: dict | None) -> dict:
    """The settings for this video: the variant's "config" over the usual ones."""
    over = (variant or {}).get("config") or {}
    if not over:
        return cfg
    out = {**cfg, **over}
    out["style"] = {**cfg["style"], **(over.get("style") or {})}
    return out


def _fallback_id(wanted: str) -> str:
    """Use the configured background if it exists, else a plain dark gradient made once."""
    from PIL import Image
    from app.core.config import BACKGROUNDS_DIR
    from app.services.backgrounds import BackgroundError, resolve_background
    try:
        resolve_background(wanted)
        return wanted
    except BackgroundError:
        path = BACKGROUNDS_DIR / "autopost-fallback.png"
        if not path.exists():
            img = Image.new("RGB", (1080, 1920))
            img.putdata([(10, 14 + y // 80, 28 + y // 40) for y in range(1920) for _ in range(1080)])
            img.save(path)
        return path.stem


def text_style(cfg: dict) -> TextSettings:
    ts = TextSettings()
    ts.card.visible = bool(cfg["style"]["textBox"])
    st = cfg["style"]
    ts.outline = bool(st["outline"])
    ts.arabic.font, ts.arabic.size = st["arabicFont"], int(st["arabicSize"])
    ts.translation.font, ts.translation.size = st["translationFont"], int(st["translationSize"])
    ts.translation.lineHeight = float(st["translationLineHeight"])
    ts.translation.color = st["translationColor"]
    # Optional placement: textPositionPct = vertical centre of the verse (20-80 % of the
    # height), arabicOffsetY = a further nudge (% of the height); header = surah name on top.
    if "textPositionPct" in st:
        ts.card.positionPct = int(st["textPositionPct"])
    if "textWidthPct" in st:  # 50-96 % of the width; narrower keeps clear of TikTok's buttons
        ts.card.widthPct = int(st["textWidthPct"])
    if "arabicOffsetY" in st:
        ts.arabic.offsetY = float(st["arabicOffsetY"])
    if "header" in st:
        ts.header.show = bool(st["header"])
    if "arabicWeight" in st:  # 400-700
        ts.arabic.weight = int(st["arabicWeight"])
    ts.glow = bool(st.get("glow", False))  # soft shadow instead of the outline
    if "arabicColor" in st:
        ts.arabic.color = st["arabicColor"]
    return ts


def render(req: RenderRequest, timeout_min: float = 45) -> tuple[Path, Path | None, dict]:
    """Render and log progress every 30 s, so a long render never looks stuck in the log."""
    job = jobs.create_job(req)
    t0 = last = time.time()
    while job.state in ("queued", "running"):
        time.sleep(3)
        now = time.time()
        if now - last >= 30:
            last = now
            log.info("Rendering: %s %d%% %s (%.0fs)", job.stage, job.progress * 100, job.detail or "", now - t0)
        if now - t0 > timeout_min * 60:
            jobs.cancel_job(job.id)
            raise RuntimeError(f"Render took over {timeout_min:.0f} minutes; canceled. The next run retries.")
    if job.state != "succeeded":
        raise RuntimeError(f"Render {job.state}: {job.error}")
    if job.result.get("leadTrimmed"):
        log.info("Cut %.2fs of quiet before the first word.", job.result["leadTrimmed"])
    light = job.result.get("lightFilename")
    return ROOT / job.result["path"], (OUTPUT_DIR / light if light else None), job.result


def _key(job: dict) -> str:
    return Path(job["file"]).stem[-40:]  # same on every run, so a later run can match the button


def _notify(text: str) -> None:
    """Best-effort Telegram note in either mode; a Telegram problem never fails a post."""
    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        return
    try:
        telegram.notify(text)
    except Exception as exc:
        log.warning("Telegram note not sent: %s", exc)


def _account_line(cfg: dict) -> str:
    """Which account a note is about; nothing while there is only one."""
    return f"\nالحساب: @{cfg['accountName']}" if cfg.get("accountName") else ""


def _approve(job: dict, state: dict, cfg: dict) -> str | None:
    """Approval mode: send once, then wait for Post / Skip. Returns 'post', 'skip' or None."""
    key = _key(job)
    if not job.get("sentToTelegram"):
        text = (f"فيديو جديد جاهز\nسورة {job['surahAr']} - الآيات {job['fromAyah']} إلى {job['toAyah']}"
                f"\nالقارئ: {job['reciterAr']}\n\nوصف TikTok:\n{job['caption']}")
        telegram.send_for_approval(ROOT / (job.get("preview") or job["file"]), text, key)
        job["sentToTelegram"] = True
        _save_state(state)
    wait = int(cfg["approvalWaitMinutes"])
    if wait:
        log.info("Waiting up to %s min for Post / Skip on Telegram.", wait)
    decision = telegram.wait_decision(key, state, wait * 60)
    _save_state(state)
    if decision == "post":
        _notify(f"✅ وصلني Post: بنشر سورة {job['surahAr']} {job['fromAyah']}-{job['toAyah']} على TikTok دلوقتي.")
    elif decision == "skip":
        _notify(f"⏭ اتخطيت سورة {job['surahAr']} {job['fromAyah']}-{job['toAyah']}.")
    return decision


def _finish(state: dict, job: dict, entry: dict, cfg: dict) -> None:
    state["history"] = (state["history"] + [{
        **{k: job[k] for k in ("surah", "fromAyah", "toAyah", "reciter")},
        **{k: job[k] for k in ("experiment", "variant") if job.get(k)}, **entry,
        "at": dt.datetime.now().isoformat(timespec="seconds")}])[-500:]
    state["cursor"], state["pending"] = job["next"], None
    if cfg.get("deleteAfterPost"):
        main_file = ROOT / job["file"]
        for f in (main_file, main_file.with_name(main_file.stem + "-dual.mp4"),
                  ROOT / job["preview"] if job.get("preview") else main_file):
            if f.is_file():
                f.unlink()
    _save_state(state)


# Pause signs and section marks in the Uthmani text; a caption opening stops at one.
PAUSE_MARKS = set("\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc\u06de\u06e9")


def opening(surah: int, a0: int, a1: int, max_words: int = 12) -> str:
    """The verse's own first words: the first ayah (plus the next if it is under 3 words,
    like الٓمٓ), whole if it is at most two words over max_words; otherwise cut at the last
    pause sign within max_words, or at max_words with …"""
    words: list[str] = []
    pauses: list[int] = []
    for ayah in qsvc.get_ayat(surah, a0, a1):
        if words:
            pauses.append(len(words))  # an ayah end is a natural stop too
        for tok in ayah["arabic"].split():
            if all(ch in PAUSE_MARKS for ch in tok):
                pauses.append(len(words))
            else:
                words.append(tok)
        if len(words) >= 3:
            break
    if len(words) <= max_words + 2:
        return " ".join(words)
    stops = [n for n in pauses if 3 <= n <= max_words]
    if stops:
        return " ".join(words[:max(stops)])
    cut = max_words
    while cut > 3 and phrases.misleading_cut(words, cut):  # never stop at لا إله
        cut -= 1
    return " ".join(words[:cut]) + " …"


# Small Quranic signs (stop marks, small high/low letters like the low meem in مِيقَٰتًۭا)
# that TikTok's caption font shows as empty boxes. The harakat stay.
_CAPTION_DROP = {chr(c) for c in range(0x06D6, 0x06EE)}


def caption_text(text: str) -> str:
    """Verse text a TikTok caption can show: ٱ becomes ا and the small signs go."""
    out = "".join(ch for ch in text.replace("\u0671", "\u0627") if ch not in _CAPTION_DROP)
    return " ".join(out.split())


def build_caption(cfg: dict, names: dict, surah: int, a0: int, a1: int, title: str = "",
                  credits: list[str] | None = None, count: int = 0) -> str:
    """Fill the caption template. count picks the comment line, so it changes every post."""
    tpl = cfg["caption"]
    prompts = [p for p in cfg.get("commentPrompts") or [] if p]
    first = caption_text(opening(surah, a0, a1, int(cfg.get("openingMaxWords", 12)))) if "{opening}" in tpl else ""
    if title and "{title}" not in tpl and "{about}" not in tpl:
        # A line of its own under the verse's line, so a title never sits inside ﴿ ﴾.
        lines = tpl.split("\n")
        at = next((i + 1 for i, line in enumerate(lines) if "{opening}" in line), 0)
        tpl = "\n".join([*lines[:at], "{title}", *lines[at:]])
    ayahs = str(a0) if a0 == a1 else f"{a0}-{a1}"
    surah_name = names.get("surahPlain") or plain(names.get("surahAr", ""))
    about = f"سورة {surah_name} {ayahs}"
    if title and plain(title) not in (surah_name, f"سورة {surah_name}"):
        about = f"{title} | {about}"
    caption = tpl.format(**names, about=about, surah=surah, fromAyah=a0, toAyah=a1, title=title, opening=first,
                         ayahs=ayahs,
                         comment=prompts[count % len(prompts)] if prompts else "",
                         credits=", ".join(dict.fromkeys(credits or [])))
    if a0 == a1:
        caption = caption.replace(f"الآيات {a0}-{a1}", f"الآية {a0}")
    return "\n".join(line for line in caption.split("\n") if line.strip())


# Harakat and Quranic marks, dropped from names used in captions and hashtags.
_MARKS = {chr(c) for c in [*range(0x064B, 0x0660), 0x0670, *range(0x06D6, 0x06EE)]}


def plain(text: str) -> str:
    """A name as people type it in a search: no harakat, آ kept whole, ٱ as ا."""
    text = unicodedata.normalize("NFC", text).replace("\u0671", "ا").replace("\u0640", "")
    out = "".join(ch for ch in text if ch not in _MARKS).strip()
    return {"سبإ": "سبأ", "النبإ": "النبأ"}.get(out, out)


def make_video(state: dict, cfg: dict) -> dict:
    rec = reciter_for_today(cfg)
    passage = None
    if cfg.get("selection", "popular") == "order":
        surah, a0, a1, durs = next_range(state["cursor"], cfg, rec["id"])
    else:
        passage, (surah, a0, a1, durs) = next_passage(state, cfg, rec["id"])
        if a1 < int(passage["to"]):
            log.info("Passage %s: ayat %s-%s now (%.0fs); next time it carries on from ayah %s.",
                     passage["id"], a0, a1, sum(d for _, d in durs), a1 + 1)
    log.info("Next: surah %s ayat %s-%s, reciter %s", surah, a0, a1, rec["id"])
    variant = pick_variant(state, cfg)
    if variant:
        log.info("Test %s: this video is variant %s.", variant["experiment"], variant["name"])
    base, cfg = cfg, variant_config(cfg, variant)
    found = None
    used = state["usedBackgrounds"] + ((cfg.get("otherAccount") or {}).get("backgrounds") or [])
    if variant and variant.get("background") == "night":
        total = sum(d for _, d in durs)
        several = len((base["experiment"] or {}).get("variants") or []) > 1
        cfg = {**cfg, "nightTurn": variant["turn"] if several else len(state["usedBackgrounds"])}
        found = night_background(total, cfg, used)
        other = next((v for v in base["experiment"]["variants"] if v["name"] == variant.get("fallback")), None)
        if not found and other:
            log.warning("No clip good enough for %s; this video uses the %s look and is recorded as it.",
                        variant["name"], other["name"])
            variant = {**other, "experiment": variant["experiment"], "turn": variant["turn"]}
            cfg = {**variant_config(base, variant), "nightTurn": variant["turn"]}
            found = night_background(total, cfg, used)
        if not found:
            log.warning("No night clip found; using the usual matched clips for this video.")
    bg, keys, credits = found or build_background(surah, a0, a1, durs, cfg, used)
    req = RenderRequest(surah=surah, fromAyah=a0, toAyah=a1, reciter=rec["id"],
                        translation=cfg["translation"], platform=cfg["platform"],
                        resolution=cfg["resolution"], quality=cfg["quality"], background=bg,
                        withLight=cfg["mode"] == "approval", text=text_style(cfg),
                        trimLeadSilence=bool(cfg.get("trimLeadSilence", True)),
                        phraseText=bool(cfg.get("phraseText")), fadeMs=int(cfg.get("fadeMs", 280)),
                        introFadeMs=int(cfg.get("introFadeMs", 0)),
                        introBlackMs=int(cfg.get("introBlackMs", 0)))
    t0 = time.time()
    log.info("Rendering the video; this usually takes several minutes.")
    path, preview, facts = render(req, float(cfg.get("renderTimeoutMinutes", 45)))
    log.info("Rendered %s in %.0fs", path, time.time() - t0)
    meta = qsvc.get_surah(surah)
    names = {"surahAr": meta.get("arabicName", ""), "surahEn": meta.get("englishName", ""),
             "reciter": rec.get("name", rec["id"]), "reciterAr": rec.get("arabicName") or rec.get("name", rec["id"])}
    names["surahPlain"] = plain(names["surahAr"])
    names["reciterTag"] = plain(names["reciterAr"]).replace(" ", "_")
    names["surahTag"] = "سورة_" + names["surahPlain"].replace(" ", "_")
    caption = build_caption(cfg, names, surah, a0, a1, (passage or {}).get("title", ""), credits,
                            len(state.get("history", [])))
    if cfg.get("phraseText"):
        done, count = int(facts.get("phraseAyahs") or 0), a1 - a0 + 1
        log.info("Text in step with the reciter: %s of %s ayat.", done, count)
        if variant and done < count:
            # Compared apart in the stats: this reciter's source has no word timestamps.
            variant = {**variant, "name": f"{variant['name']}-whole"}
    # The cover: a moment when the first words are fully on screen.
    cover_ms = int(min(1000, float(facts.get("firstTextEnd") or 0) * 500)) + int(req.introFadeMs + req.introBlackMs)
    job = {**names, "coverMs": cover_ms, "file": rel_to_root(path), "preview": rel_to_root(preview) if preview else None,
           "caption": caption,
           "surah": surah, "fromAyah": a0, "toAyah": a1, "reciter": rec["id"], "backgrounds": keys,
           "passage": passage["id"] if passage else None,
           **({"experiment": variant["experiment"], "variant": variant["name"]} if variant else {}),
           "next": _advance(surah, a1) if passage is None else state["cursor"]}
    state["pending"] = job
    state["usedBackgrounds"] = (state["usedBackgrounds"] + keys)[-200:]
    _save_state(state)
    return job


def _post(job: dict, cfg: dict) -> dict:
    """Publish one video; returns the history entry. Raises if it did not go out."""
    path = ROOT / job["file"]
    if cfg.get("poster", "zernio") == "zernio":
        res = zernio.post_video(path, job["caption"], {**cfg["zernio"], "coverMs": job.get("coverMs")})
        log.info("Zernio post %s: %s %s", res["publishId"], res["status"], res["url"])
        wait = float(cfg["zernio"].get("linkWaitMinutes", 10)) * 60
        if not res["url"] and res["publishId"] and res["status"] != "ALREADY_POSTED" and wait > 0:
            log.info("Waiting up to %.0f min for TikTok's link to the video.", wait / 60)
            got = zernio.wait_url(res["publishId"], wait)
            log.info("Zernio post %s now: %s %s %s", res["publishId"], got["status"], got["url"], got["error"])
            res["status"], res["url"] = got["status"] or res["status"], got["url"]
            if got["status"] == "failed":
                res["error"] = got["error"] or "TikTok refused the video"
        return {"publishId": res["publishId"], "status": res["status"], "url": res["url"], "via": "zernio",
                **({"error": res["error"]} if res.get("error") else {})}
    res = tiktok.post_video(path, job["caption"], cfg["tiktok"])
    status = tiktok.wait_status(res["publish_id"])
    log.info("TikTok %s: %s", res["publish_id"], status.get("status"))
    if status.get("status") == "FAILED":
        raise RuntimeError(f"TikTok processing failed: {status.get('fail_reason')}")
    return {"publishId": res["publish_id"], "status": status.get("status"), "via": "tiktok"}


def handle(job: dict, state: dict, cfg: dict) -> str:
    """Approve (if needed) and post one video. Returns 'waiting' or 'done'."""
    if cfg["mode"] == "approval" and job.get("decision") != "post":
        decision = _approve(job, state, cfg)
        if decision is None:
            log.info("No answer yet on %s %s-%s; still waiting.", job["surahEn"], job["fromAyah"], job["toAyah"])
            return "waiting"
        if decision == "skip":
            log.info("Skipped by you; moving on to the next ayat.")
            _finish(state, job, {"status": "SKIPPED"}, cfg)
            return "done"
        # Keep the press with the video: its buttons are gone now, so if posting fails
        # the next run posts it again without waiting for a press that can't come.
        job["decision"] = "post"
        _save_state(state)
    elif job.get("decision") == "post":
        log.info("Posting %s %s-%s again (you pressed Post earlier).", job["surahEn"], job["fromAyah"], job["toAyah"])
    elif job.get("sentToTelegram"):
        # Auto mode, but this video was sent for approval before the switch: honor a Skip
        # pressed since, otherwise post it like any other video.
        try:
            if telegram.wait_decision(_key(job), state, 0) == "skip":
                log.info("You skipped %s %s-%s on Telegram; not posting it.", job["surahEn"], job["fromAyah"], job["toAyah"])
                _finish(state, job, {"status": "SKIPPED"}, cfg)
                _notify(f"⏭ اتخطيت سورة {job['surahAr']} {job['fromAyah']}-{job['toAyah']}." + _account_line(cfg))
                return "done"
        except Exception as exc:
            log.warning("Could not check Telegram for a Skip (%s); posting.", exc)
        job["decision"] = "post"
        _save_state(state)
    entry = _post(job, cfg)
    _finish(state, job, entry, cfg)
    what = f"سورة {job['surahAr']} {job['fromAyah']}-{job['toAyah']} بصوت {job.get('reciterAr', '')}"
    if job.get("variant") and not state.get("account"):  # the test is on the main account only
        what += f" (شكل الاختبار: {job['variant']})"
    if entry.get("error"):  # accepted by Zernio, then refused by TikTok; not retried (it would duplicate)
        _notify(f"⚠️ TikTok رفض {what}: {entry['error']}" + _account_line(cfg))
    elif entry.get("url"):
        _notify(f"✅ اتنشر على TikTok: {what}{_account_line(cfg)}\n{entry['url']}")
    else:
        _notify(f"✅ اتبعت لـ TikTok: {what}{_account_line(cfg)}\nلسه بيتجهز، هيظهر على حسابك خلال دقايق.")
    return "done"


def main(dry_run: bool = False, skip_pending: bool = False, post_pending: bool = False) -> int:
    OUTPUT_DIR.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(OUTPUT_DIR / "autopost.log", encoding="utf-8")])
    cfg = _load(CONFIG_FILE, DEFAULTS)
    cfg["tiktok"] = {**DEFAULTS["tiktok"], **cfg.get("tiktok", {})}
    cfg["style"] = {**DEFAULTS["style"], **cfg.get("style", {})}
    cfg["zernio"] = {**DEFAULTS["zernio"], **cfg.get("zernio", {})}
    flags = {"dry_run": dry_run, "skip_pending": skip_pending, "post_pending": post_pending}
    second = zernio.handle(cfg.get("secondUsername") or "")
    if not second:
        return _run_account(cfg, "", **flags)
    first = zernio.handle(cfg["zernio"]["username"])
    failed = _run_account({**cfg, "accountName": first, "otherAccount": _posted_by("second")}, "", **flags)
    # Whatever happened above, the second account still gets its turn.
    log.info("Second account: @%s", second)
    mine = {**cfg, "accountName": second, "selection": "popular", "otherAccount": _posted_by(""),
            "zernio": {**cfg["zernio"], "username": second}}
    return _run_account(mine, "second", problem=_second_problem(cfg, first, second), **flags) or failed


def _second_problem(cfg: dict, first: str, second: str) -> str:
    """Why the second account can't post with these settings ("" = it can)."""
    if not first or first == second:
        return '"secondUsername" must differ from "zernio": {"username"}, the main account, and both must be set'
    if cfg.get("poster", "zernio") != "zernio":
        return 'the second account needs "poster": "zernio"'
    if cfg["mode"] != "auto":  # two videos can't share one Telegram answer queue
        return 'the second account needs "mode": "auto"'
    return ""


def _run_account(cfg: dict, account: str, dry_run: bool = False, skip_pending: bool = False,
                 post_pending: bool = False, problem: str = "") -> int:
    """One account's turn: post its waiting video, or make and post a new one. Never raises."""
    state: dict = {}
    try:
        if problem:
            raise RuntimeError(problem)
        state = _load(_state_file(account), {"cursor": cfg["start"], "pending": None, "history": [],
                                             "usedBackgrounds": []})
        if account:
            state["account"] = account
        job = state.get("pending")
        if job and not (ROOT / job["file"]).exists():
            log.warning("Pending video file is gone; making it again.")
            state["pending"] = job = None
        if job and skip_pending:  # e.g. its Telegram message was deleted, so it can't be answered
            log.info("Dropping the waiting video %s %s-%s as asked; making a new one.",
                     job["surahEn"], job["fromAyah"], job["toAyah"])
            _finish(state, job, {"status": "SKIPPED"}, cfg)
            job = None
        if job and post_pending and not skip_pending:  # e.g. you pressed Post and it failed
            log.info("Posting the waiting video %s %s-%s as asked.", job["surahEn"], job["fromAyah"], job["toAyah"])
            job["decision"] = "post"
            _save_state(state)
        if dry_run:
            job = job or make_video(state, cfg)
            log.info("Dry run: not posting. Caption:\n%s", job["caption"])
            return 0
        if job:  # earlier video: answer from Telegram, or a post that failed last time
            if handle(job, state, cfg) == "waiting" or cfg["mode"] != "approval":
                return 0
        handle(make_video(state, cfg), state, cfg)
        return 0
    except Exception as exc:
        log.exception("Autopost run failed; the next run retries.")
        pending = state.get("pending") or {}
        retry = (" هحاول أنشره تاني في الـ run الجاية."
                 if pending.get("decision") == "post" or (pending and cfg.get("mode") != "approval") else "")
        _notify(f"Autopost failed: {exc}{retry}{_account_line(cfg)}")
        return 1
