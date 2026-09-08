"""Trusted Arabic tafsir, cached locally. Allowlisted alquran.cloud editions only."""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests

from app.core.config import DATA_DIR

TAFSIR_DIR = DATA_DIR / "tafsir"
TAFSIR_DIR.mkdir(parents=True, exist_ok=True)

ALQURAN = "https://api.alquran.cloud/v1"
_HTML_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_LOCK = threading.Lock()

# Same host the project already uses for Uthmani text + Saheeh. Arabic first.
TAFSIR_ALLOWLIST: tuple[dict[str, str], ...] = (
    {
        "id": "ar.muyassar",
        "name": "Tafsir al-Muyassar",
        "language": "ar",
        "attribution": "Tafsir al-Muyassar (King Fahd Complex), via api.alquran.cloud",
    },
    {
        "id": "ar.jalalayn",
        "name": "Tafsir al-Jalalayn",
        "language": "ar",
        "attribution": "Tafsir al-Jalalayn, via api.alquran.cloud",
    },
)


@dataclass
class TafsirRecord:
    surah: int
    ayah: int
    source_id: str
    source_name: str
    language: str
    text: str
    attribution: str

    @property
    def available(self) -> bool:
        return bool(self.text.strip())


def _clean(text: str) -> str:
    text = _HTML_RE.sub(" ", text or "")
    return _SPACE_RE.sub(" ", text).strip()


def _cache_path(source_id: str, surah: int):
    return TAFSIR_DIR / source_id / f"{int(surah):03d}.json"


def _read_cache(source_id: str, surah: int) -> dict[str, Any] | None:
    path = _cache_path(source_id, surah)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("ayahs"), dict):
        return None
    return data


def _write_cache(source_id: str, surah: int, payload: dict[str, Any]) -> None:
    path = _cache_path(source_id, surah)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _fetch_surah(source_id: str, surah: int) -> dict[str, str]:
    url = f"{ALQURAN}/surah/{int(surah)}/{source_id}"
    r = requests.get(url, timeout=30, headers={"Accept": "application/json"})
    r.raise_for_status()
    body = r.json()
    if body.get("code") != 200:
        raise RuntimeError(f"tafsir {source_id} for surah {surah} returned {body.get('code')}")
    ayahs = ((body.get("data") or {}).get("ayahs")) or []
    out: dict[str, str] = {}
    for item in ayahs:
        if not isinstance(item, dict):
            continue
        n = item.get("numberInSurah") or item.get("number")
        text = _clean(str(item.get("text") or ""))
        if n and text:
            out[str(int(n))] = text
    if not out:
        raise RuntimeError(f"tafsir {source_id} for surah {surah} had no ayah text")
    return out


def _ensure_surah(meta: dict[str, str], surah: int) -> dict[str, Any]:
    source_id = meta["id"]
    cached = _read_cache(source_id, surah)
    if cached:
        return cached
    with _LOCK:
        cached = _read_cache(source_id, surah)
        if cached:
            return cached
        ayahs = _fetch_surah(source_id, surah)
        payload = {
            "source": source_id,
            "name": meta["name"],
            "language": meta["language"],
            "attribution": meta["attribution"],
            "surah": int(surah),
            "fetchedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "host": "api.alquran.cloud",
            "ayahs": ayahs,
        }
        _write_cache(source_id, surah, payload)
        return payload


def get_tafsir(surah: int, ayah: int) -> TafsirRecord | None:
    """Arabic tafsir for one ayah, allowlist order, cached by source+surah."""
    for meta in TAFSIR_ALLOWLIST:
        try:
            data = _ensure_surah(meta, surah)
        except Exception:
            continue
        text = _clean(str((data.get("ayahs") or {}).get(str(int(ayah))) or ""))
        if not text:
            continue
        return TafsirRecord(
            surah=int(surah),
            ayah=int(ayah),
            source_id=str(data.get("source") or meta["id"]),
            source_name=str(data.get("name") or meta["name"]),
            language=str(data.get("language") or "ar"),
            text=text,
            attribution=str(data.get("attribution") or meta["attribution"]),
        )
    return None
