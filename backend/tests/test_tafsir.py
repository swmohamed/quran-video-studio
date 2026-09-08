"""Trusted tafsir cache: allowlist only, no invented meaning."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")

import app.services.tafsir as tafsirsvc
from app.services.tafsir import TAFSIR_ALLOWLIST, TafsirRecord, get_tafsir

all_pass = True


def check(name: str, ok: bool, extra: str = "") -> None:
    global all_pass
    all_pass &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' -- ' + extra) if extra else ''}")


print("== allowlist ==")
ids = [x["id"] for x in TAFSIR_ALLOWLIST]
check("muyassar first", ids[0] == "ar.muyassar", str(ids))
check("jalalayn fallback", "ar.jalalayn" in ids, str(ids))
check("Arabic only", all(x["language"] == "ar" for x in TAFSIR_ALLOWLIST))
check("alquran.cloud only", all("alquran.cloud" in x["attribution"] for x in TAFSIR_ALLOWLIST))

print("== cache by surah + source ==")
_orig_dir = tafsirsvc.TAFSIR_DIR
_orig_fetch = tafsirsvc._fetch_surah
fetch_calls: list[tuple[str, int]] = []


def _fake_fetch(source_id: str, surah: int) -> dict[str, str]:
    fetch_calls.append((source_id, surah))
    if source_id != "ar.muyassar":
        raise RuntimeError("unused edition")
    return {
        "65": "والله أنزل من السحاب مطرًا، فأخرج به النبات من الأرض بعد أن كانت قاحلة يابسة",
        "66": "وإن لكم في الأنعام لعبرة، نسقيكم مما في بطونها من لبن خالص",
    }


try:
    with tempfile.TemporaryDirectory() as tmp:
        tafsirsvc.TAFSIR_DIR = Path(tmp)
        tafsirsvc._fetch_surah = _fake_fetch
        first = get_tafsir(16, 65)
        second = get_tafsir(16, 65)
        other = get_tafsir(16, 66)
        check("returns record", isinstance(first, TafsirRecord) and first.available)
        check("source muyassar", first is not None and first.source_id == "ar.muyassar")
        check("language ar", first is not None and first.language == "ar")
        check("65 has rain tafsir", first is not None and "مطر" in first.text)
        check("66 has livestock tafsir", other is not None and "أنعام" in other.text)
        check("ayahs differ", first is not None and other is not None and first.text != other.text)
        check("fetched once per surah+source", fetch_calls == [("ar.muyassar", 16)], str(fetch_calls))
        cache = Path(tmp) / "ar.muyassar" / "016.json"
        check("cache file written", cache.exists(), str(cache))
        fetch_calls.clear()
        again = get_tafsir(16, 65)
        check("second read uses cache", fetch_calls == [] and again is not None and "مطر" in again.text)
finally:
    tafsirsvc.TAFSIR_DIR = _orig_dir
    tafsirsvc._fetch_surah = _orig_fetch

print("== no invented tafsir ==")
_orig_ensure = tafsirsvc._ensure_surah


def _fail_all(meta, surah):
    raise RuntimeError("offline")


try:
    tafsirsvc._ensure_surah = _fail_all
    missing = get_tafsir(16, 65)
    check("unavailable returns None", missing is None)
    check("does not invent text", missing is None)
finally:
    tafsirsvc._ensure_surah = _orig_ensure

print("== jalalayn when muyassar fails ==")


def _jalalayn_only(meta, surah):
    if meta["id"] == "ar.muyassar":
        raise RuntimeError("muyassar down")
    return {
        "source": meta["id"],
        "name": meta["name"],
        "language": "ar",
        "attribution": meta["attribution"],
        "ayahs": {"1": "هو الله الواحد الأحد"},
    }


try:
    tafsirsvc._ensure_surah = _jalalayn_only
    rec = get_tafsir(112, 1)
    check("falls back to jalalayn", rec is not None and rec.source_id == "ar.jalalayn", getattr(rec, "source_id", None))
    check("keeps Arabic text", rec is not None and "الله" in rec.text)
finally:
    tafsirsvc._ensure_surah = _orig_ensure

print("== live alquran.cloud (optional) ==")
try:
    live_65 = get_tafsir(16, 65)
    live_66 = get_tafsir(16, 66)
    live_89 = get_tafsir(89, 1)
    if live_65 and live_66:
        check("live 16:65 Arabic", "مطر" in live_65.text or "ماء" in live_65.text, live_65.source_id)
        check("live 16:66 different", live_65.text != live_66.text)
        check("live 16:66 livestock", "أنعام" in live_66.text or "لبن" in live_66.text, live_66.source_id)
        check("live source allowlisted", live_65.source_id in ids)
        if live_89:
            check("live 89:1 independent", live_89.text != live_65.text)
    else:
        print("  [SKIP] live tafsir unavailable")
except Exception as exc:
    print(f"  [SKIP] live tafsir -- {type(exc).__name__}")

if not all_pass:
    sys.exit(1)
print("OK")
