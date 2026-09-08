"""Reciter registry + on-demand verse audio downloads (everyayah.com, SSSAAA.mp3).

reciters.json is grouped by person. Each person has one or more recitation
versions. Preview/render still address a version by its `id` (existing IDs
are unchanged). Timestamps and audio always belong to that version only.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import requests

from app.core.config import DATA_DIR, RECITERS_DIR


class ReciterError(RuntimeError):
    pass


def _as_person(raw: dict) -> dict:
    versions = raw.get("versions")
    if versions:
        return raw
    # Legacy flat record: the person is the single version.
    version = {k: v for k, v in raw.items() if k not in ("name", "arabicName")}
    version.setdefault("id", raw["id"])
    version.setdefault("label", "Murattal")
    return {
        "id": raw["id"],
        "name": raw["name"],
        "arabicName": raw.get("arabicName"),
        "defaultVersion": raw["id"],
        "versions": [version],
    }


@lru_cache(maxsize=1)
def _bundle() -> tuple[list[dict], dict[str, dict]]:
    path = DATA_DIR / "reciters.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    people: list[dict] = []
    versions: dict[str, dict] = {}
    for raw in data["reciters"]:
        person = _as_person(raw)
        listed = []
        for ver in person["versions"]:
            merged = {
                "personId": person["id"],
                "name": person["name"],
                "arabicName": person.get("arabicName"),
                "label": ver.get("label") or "Murattal",
                **ver,
            }
            versions[merged["id"]] = merged
            listed.append(merged)
        people.append({
            "id": person["id"],
            "name": person["name"],
            "arabicName": person.get("arabicName"),
            "defaultVersion": person.get("defaultVersion") or listed[0]["id"],
            "versions": listed,
        })
    return people, versions


def _people() -> list[dict]:
    return _bundle()[0]


def _versions() -> dict[str, dict]:
    return _bundle()[1]


def iter_versions() -> list[dict]:
    """Flat version records (what preview/render resolve)."""
    return list(_versions().values())


def version_mode(rec: dict) -> str:
    from app.services.surah_audio import reciter_provider
    return "continuous" if reciter_provider(rec) else "verses"


def list_reciters() -> list[dict]:
    out = []
    for person in _people():
        versions = []
        cached = 0
        for ver in person["versions"]:
            audio_dir = RECITERS_DIR / ver["id"]
            count = len(list(audio_dir.glob("*.mp3"))) if audio_dir.exists() else 0
            cached += count
            versions.append({
                "id": ver["id"],
                "label": ver.get("label") or "Murattal",
                "mode": version_mode(ver),
            })
        entry = {
            "id": person["id"],
            "name": person["name"],
            "defaultVersion": person["defaultVersion"],
            "cachedAudioCount": cached,
            "versions": versions,
        }
        if person.get("arabicName"):
            entry["arabicName"] = person["arabicName"]
        out.append(entry)
    return out


def get_reciter(id_: str) -> dict:
    versions = _versions()
    if id_ in versions:
        return versions[id_]
    for person in _people():
        if person["id"] == id_:
            return versions[person["defaultVersion"]]
    raise ReciterError(f"Unknown reciter '{id_}'")


def ayah_filename(surah: int, ayah: int) -> str:
    return f"{surah:03d}{ayah:03d}.mp3"


def local_audio_path(reciter_id: str, surah: int, ayah: int) -> Path:
    return RECITERS_DIR / reciter_id / ayah_filename(surah, ayah)


def download_ayah(reciter_id: str, surah: int, ayah: int) -> Path:
    """Download one verse file if missing. Returns local path."""
    dest = local_audio_path(reciter_id, surah, ayah)
    if dest.exists() and dest.stat().st_size > 1024:
        return dest
    rec = get_reciter(reciter_id)
    remote = (rec.get("remoteUrl") or "").rstrip("/")
    if not remote:
        raise ReciterError(
            f"Recitation '{reciter_id}' has no verse-by-verse files for the "
            f"same recording. Continuous audio is required for this version."
        )
    url = f"{remote}/{ayah_filename(surah, ayah)}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    try:
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(tmp, "wb") as fh:
                for chunk in r.iter_content(chunk_size=64 * 1024):
                    fh.write(chunk)
    except requests.RequestException as exc:
        raise ReciterError(
            f"Could not download recitation audio for {surah}:{ayah} "
            f"(reciter {reciter_id}): {exc}"
        ) from exc
    if tmp.stat().st_size < 1024:
        tmp.unlink(missing_ok=True)
        raise ReciterError(f"Recitation audio for {surah}:{ayah} downloaded empty.")
    tmp.replace(dest)
    return dest
