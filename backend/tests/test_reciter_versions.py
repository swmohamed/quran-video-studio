"""Reciter version registry: existing IDs stay valid; Al-Banna is present."""
from __future__ import annotations

import sys

sys.path.insert(0, ".")

from app.services import reciters as recsvc
from app.services import surah_audio

all_pass = True


def check(name: str, ok: bool, extra: str = "") -> None:
    global all_pass
    all_pass &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + extra) if extra else ''}")


recsvc._bundle.cache_clear()
people = recsvc.list_reciters()
by_person = {p["id"]: p for p in people}
versions = {v["id"]: v for v in recsvc.iter_versions()}

print("== people + versions ==")
check("alafasy person exists", "alafasy" in by_person)
check("banna person exists", "banna" in by_person)
check("banna arabic name", by_person["banna"].get("arabicName") == "محمود علي البنا")
check("alafasy default version id unchanged", recsvc.get_reciter("alafasy")["id"] == "alafasy")
check("abdulbasit default still QUL 2", recsvc.get_reciter("abdulbasit").get("qulId") == 2)
check("abdulbasit has mujawwad", "abdulbasit-mujawwad" in versions)
check("husary has mujawwad + muallim", "husary-mujawwad" in versions and "husary-muallim" in versions)
check("minshawi has mujawwad", "minshawi-mujawwad" in versions)
check("muaiqly has mujawwad", "muaiqly-mujawwad" in versions)
check("banna mujawwad timed", recsvc.get_reciter("banna-mujawwad").get("mp3quranReadId") == 122)
check("banna murattal is verse fallback", surah_audio.reciter_provider(recsvc.get_reciter("banna")) is None)
check("banna id is the murattal verse set", recsvc.get_reciter("banna")["id"] == "banna")
check("person default is mujawwad", by_person["banna"]["defaultVersion"] == "banna-mujawwad")

print("== providers stay paired to the same version ==")
for vid, expect in (
    ("alafasy", ("qdc", 7)),
    ("abdulbasit", ("qul", 2)),
    ("abdulbasit-mujawwad", ("qul", 1)),
    ("husary", ("qul", 6)),
    ("husary-mujawwad", ("qul", 164)),
    ("husary-muallim", ("qul", 12)),
    ("minshawi", ("qul", 9)),
    ("minshawi-mujawwad", ("qul", 8)),
    ("muaiqly", ("qul", 65)),
    ("muaiqly-mujawwad", ("mp3quran", 133)),
    ("banna-mujawwad", ("mp3quran", 122)),
    ("ayyub", ("everyayah", 37)),
):
    rec = recsvc.get_reciter(vid)
    check(f"{vid} provider", surah_audio.reciter_provider(rec) == expect, str(surah_audio.reciter_provider(rec)))

print("== unknown id ==")
try:
    recsvc.get_reciter("not-a-reciter")
    check("unknown raises", False)
except recsvc.ReciterError:
    check("unknown raises", True)

if not all_pass:
    sys.exit(1)
print("OK")
