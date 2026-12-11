"""Unit tests: the popular-passages list and how auto-post picks from it."""
from __future__ import annotations

import datetime as dt
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, ".")

from autopost import passages as P

ROOT = Path(__file__).resolve().parents[2]
all_pass = True


def check(name: str, ok: bool, extra: str = "") -> None:
    global all_pass
    all_pass &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + extra) if extra else ''}")


surahs = {s["number"]: s["ayahCount"] for s in json.loads((ROOT / "data/surahs.json").read_text(encoding="utf-8"))["surahs"]}
items = P.load(ROOT / "data/passages.json")
raw = json.loads((ROOT / "data/passages.json").read_text(encoding="utf-8"))["passages"]

print("== passages.json ==")
bad = [p["id"] for p in items if not (1 <= p["from"] <= p["to"] <= surahs.get(p["surah"], 0))]
check("every range is inside its surah", not bad, ", ".join(bad))
check("no duplicate lines", len(items) == len(raw))
check("at most 10 ayat per passage", all(p["to"] - p["from"] < 10 for p in items))
general = [p for p in items if not p.get("only")]
check("at least 150 everyday passages", len(general) >= 150, str(len(general)))
check("only is friday / ramadan / hajj", {p.get("only") for p in items} <= {None, "friday", "ramadan", "hajj"})
for r in ("friday", "ramadan", "hajj", "night"):
    check(f"has {r} passages", any(r in p.get("tags", []) or p.get("only") == r for p in items))

print("== hijri ==")
check("1 Ramadan 1447 = 18 Feb 2026", P.hijri(dt.date(2026, 2, 18)) == (1447, 9, 1))
check("10 Dhul Hijjah 1447 = 27 May 2026", P.hijri(dt.date(2026, 5, 27)) == (1447, 12, 10))
check("Friday daytime -> friday", P.active_rules(dt.datetime(2026, 12, 11, 10), {}) == ["friday"])
check("Friday 22:00 -> night", P.active_rules(dt.datetime(2026, 12, 11, 22), {}) == ["night"])
check("Thursday 19:00 -> friday", P.active_rules(dt.datetime(2026, 12, 10, 19), {}) == ["friday"])
check("Friday 19:00 -> nothing", P.active_rules(dt.datetime(2026, 12, 11, 19), {}) == [])
check("Thursday 06:00 -> nothing", P.active_rules(dt.datetime(2026, 12, 10, 6), {}) == [])
check("Ramadan day -> ramadan", P.active_rules(dt.datetime(2026, 2, 25, 14), {}) == ["ramadan"])
check("offset moves the start", P.active_rules(dt.datetime(2026, 2, 17, 14), {"hijriOffsetDays": 1}) == ["ramadan"])


def simulate(start: dt.datetime, days: int, hours: list[int], seed: int = 1) -> list[tuple[dt.datetime, dict]]:
    st: dict = {}
    rng = random.Random(seed)
    out = []
    for d in range(days):
        for h in hours:
            now = start + dt.timedelta(days=d, hours=h)
            out.append((now, P.pick(items, st, now, {}, rng)))
    return out


def min_gap(run: list[tuple[dt.datetime, dict]]) -> int:
    last: dict[str, dt.datetime] = {}
    gap = 10**6
    for now, p in run:
        if p["id"] in last:
            gap = min(gap, (now.date() - last[p["id"]].date()).days)
        last[p["id"]] = now
    return gap


print("== picking, 6 a day (every 4 hours) ==")
six = simulate(dt.datetime(2026, 12, 1), 200, [2, 6, 10, 14, 18, 22])
check("no passage within 30 days", min_gap(six) >= 30, f"shortest gap {min_gap(six)} days")
def kahf_window(now: dt.datetime) -> bool:
    return (now.weekday() == 3 and now.hour >= 18) or (now.weekday() == 4 and now.hour < 18)


fri = [p for now, p in six if kahf_window(now) and 4 <= now.hour < 21]
check("Al-Kahf / Al-Jumu'ah from Thursday evening to Friday afternoon",
      sum(p.get("only") == "friday" for p in fri) >= len(fri) // 2)
check("friday-only passages never outside that window",
      all(kahf_window(now) for now, p in six if p.get("only") == "friday"))
night = [p for now, p in six if now.hour in (22, 2)]
share = sum("night" in p.get("tags", []) for p in night) / len(night)
check("late slots mostly night passages", share > 0.5, f"{share:.0%}")
ram = [p for now, p in six if P.hijri(now.date())[1] == 9]
check("Ramadan passages in Ramadan", any(p.get("only") == "ramadan" for p in ram))
check("Ramadan-only passages only in Ramadan",
      all(P.hijri(now.date())[1] == 9 for now, p in six if p.get("only") == "ramadan"))
check("Hajj-only passages only on 1-13 Dhul Hijjah",
      all(P.hijri(now.date())[1] == 12 and P.hijri(now.date())[2] <= 13 for now, p in six if p.get("only") == "hajj"))
used = Counter(p["id"] for _, p in six if not p.get("only"))
check("every everyday passage gets used", len(used) == len(general), f"{len(used)}/{len(general)}")

print("== picking, 3 a day (06:00, 19:00, 22:00) ==")
three = simulate(dt.datetime(2026, 12, 1), 200, [6, 19, 22], seed=2)
check("no passage within 30 days", min_gap(three) >= 30, f"shortest gap {min_gap(three)} days")
k3 = [p for now, p in three if (now.weekday(), now.hour) in ((3, 19), (4, 6))]
check("Thursday 19:00 and Friday 06:00 get Al-Kahf / Al-Jumu'ah",
      sum(p.get("only") == "friday" for p in k3) >= len(k3) * 0.9, f"{sum(p.get('only') == 'friday' for p in k3)}/{len(k3)}")
n3 = [p for now, p in three if now.hour == 22]
check("22:00 gets night verses", sum("night" in p.get("tags", []) for p in n3) / len(n3) > 0.6)
check("no Al-Kahf on Friday 19:00",
      not any(p.get("only") == "friday" for now, p in three if (now.weekday(), now.hour) == (4, 19)))

print("== state survives a save ==")
st: dict = {}
P.pick(items, st, dt.datetime(2026, 12, 12, 10), {})
st2 = json.loads(json.dumps(st))
p2 = P.pick(items, st2, dt.datetime(2026, 12, 12, 14), {})
check("round-trips through JSON", p2["id"] not in st["lastUsed"])

print("\nALL PASS" if all_pass else "\nSOME FAILED")
sys.exit(0 if all_pass else 1)
