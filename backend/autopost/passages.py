"""Picks the next passage from data/passages.json ("popular" selection).

Every passage is used once, in shuffled order, before any comes back, and a
passage is never reused within minRepeatDays. On top of that a few slots are
steered by the day: Al-Kahf from Thursday evening to Friday afternoon (the
sunnah window, Thursday sunset to Friday sunset, taken as 18:00 to 18:00),
night verses in the late slots, fasting
verses in Ramadan and Hajj verses in early Dhul Hijjah. Passages marked
"only" are kept for their day or season. Hijri dates are computed offline with
the tabular calendar, which can be a day off the moon sighting; hijriOffsetDays
in the config corrects that.
"""
from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

RULE_DEFAULTS = {"ramadan": 2, "hajj": 2, "friday": 2, "night": 2}  # passages per day for each rule
NIGHT_HOURS = (21, 4)  # 21:00 up to 03:59 local time
KAHF_FROM_HOUR = 18    # Thursday 18:00 to Friday 17:59 local time


def load(path: Path) -> list[dict]:
    items = json.loads(path.read_text(encoding="utf-8"))["passages"]
    seen: set[str] = set()
    out = []
    for p in items:
        p = {**p, "id": pid(p)}
        if p["id"] not in seen:
            seen.add(p["id"])
            out.append(p)
    return out


def pid(p: dict) -> str:
    return f"{int(p['surah'])}:{int(p['from'])}-{int(p['to'])}"


def hijri(day: dt.date) -> tuple[int, int, int]:
    """(year, month, day) in the tabular Islamic calendar."""
    l = day.toordinal() + 1721425 - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = ((10985 - l) // 5316) * ((50 * l) // 17719) + (l // 5670) * ((43 * l) // 15238)
    l = l - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    m = (24 * l) // 709
    return 30 * n + j - 30, m, l - (709 * m) // 24


def active_rules(now: dt.datetime, cfg: dict) -> list[str]:
    """Rules that apply to this slot, most important first."""
    _, hm, hd = hijri(now.date() + dt.timedelta(days=int(cfg.get("hijriOffsetDays", 0))))
    night = now.hour >= NIGHT_HOURS[0] or now.hour < NIGHT_HOURS[1]
    rules = []
    if hm == 9:
        rules.append("ramadan")
    if hm == 12 and hd <= 13:
        rules.append("hajj")
    kahf = (now.weekday() == 3 and now.hour >= KAHF_FROM_HOUR) or (now.weekday() == 4 and now.hour < KAHF_FROM_HOUR)
    if kahf and not night:
        rules.append("friday")
    if night:
        rules.append("night")
    return rules


def pick(passages: list[dict], st: dict, now: dt.datetime, cfg: dict,
         rng: random.Random | None = None, others: dict[str, str] | None = None) -> dict:
    """Choose the next passage and record it in st (the 'passages' part of the state).
    others = {passage id: day} posted on the user's other account: those come last, and
    a day rule (Ramadan has few passages) gives way to the usual ones within a week of it."""
    rng = rng or random.Random()
    gap = int(cfg.get("minRepeatDays", 30))
    quotas = {**RULE_DEFAULTS, **cfg.get("passageRules", {})}
    today = now.date().isoformat()
    last = st.setdefault("lastUsed", {})
    if st.get("day") != today:
        st["day"], st["dayCount"] = today, {}
    by_id = {p["id"]: p for p in passages}

    def fresh(p: dict) -> bool:
        used = last.get(p["id"])
        return not used or (now.date() - dt.date.fromisoformat(used)).days >= gap

    week_ago = (now.date() - dt.timedelta(days=7)).isoformat()

    def taken(i: str) -> str:
        """The day the other account posted it, if within minRepeatDays; else ""."""
        day = (others or {}).get(i, "")
        return day if day and (now.date() - dt.date.fromisoformat(day)).days < gap else ""

    chosen, rule = None, None
    cycle = [i for i in st.get("cycle", []) if i in by_id]
    for r in active_rules(now, cfg):
        if st["dayCount"].get(r, 0) >= int(quotas.get(r, 0)):
            continue
        pool = [p for p in passages if r in p.get("tags", []) or p.get("only") == r]
        pool = [p for p in pool if fresh(p) and taken(p["id"]) <= week_ago]
        if pool:
            # least recently used first; untouched ones in random order
            rng.shuffle(pool)
            pool.sort(key=lambda p: (taken(p["id"]), last.get(p["id"], "")))
            chosen, rule = pool[0], r
            break
    if chosen is None:
        general = {p["id"] for p in passages if not p.get("only")}
        cycle = [i for i in cycle if i in general]
        if not cycle:
            cycle = sorted(general)
            rng.shuffle(cycle)
            # anything used recently goes to the back of the new round
            cycle.sort(key=lambda i: not fresh(by_id[i]))
        ready = [i for i in cycle if fresh(by_id[i])]
        nxt = min(ready, key=taken) if ready else cycle[0]  # the first one, unless the other account has it
        chosen = by_id[nxt]
    if rule:
        st["dayCount"][rule] = st["dayCount"].get(rule, 0) + 1
    st["cycle"] = [i for i in cycle if i != chosen["id"]]
    last[chosen["id"]] = today
    return chosen
