"""Per-ayah visual intent, grounded in trusted Arabic tafsir before the model runs."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.services import ayah_visuals as visuals
from app.services.ai_client import complete
from app.services.ai_settings import AiConfigError
from app.services.tafsir import TafsirRecord

VAGUE_QUERIES = {
    "cinematic nature",
    "peaceful sky",
    "night sky",
    "cinematic sky",
    "beautiful nature",
    "peaceful nature",
    "cinematic landscape",
    "aesthetic nature",
}

_SKYISH_FILLER = {"night sky", "stars", "starry", "galaxy", "nebula", "milky way"}

SYSTEM_PROMPT = """You are the Quran Visual Intent Engine for Quran Video Studio.

This is Quranic content and must be handled with high semantic accuracy.

You are NOT a Quran commentator.

Use the supplied trusted Arabic Tafsir as the primary grounding source.
Use the Arabic Quran text and trusted English translation as supporting context.

Never introduce a meaning that is not supported by the supplied sources.
Do not rely on pretrained memory instead of the provided Tafsir.

Your ONLY task is to convert the grounded Ayah meaning into respectful,
concrete stock-video search concepts.

Analyze Arabic directly when available.

Generate final search queries in English for stock-video providers.

Prefer concrete visual concepts over vague cinematic terms.

If the meaning cannot safely or clearly be represented visually,
return a symbolic respectful concept and lower confidence instead of guessing.

Never literally depict Allah, Prophets, Angels, Jinn, unseen matters,
or Paradise/Hell as factual visual representations.

Return structured JSON only with this shape:
{"theme_ar":"...","theme_en":"...","mood":["..."],"visual_subjects":["..."],"search_queries":["..."],"avoid":["..."],"grounding_confidence":"high"}
grounding_confidence must be one of: high, medium, low.
"""


class IntentError(ValueError):
    """Model output could not be used. Caller should fall back to lexicon match."""


@dataclass
class VisualIntent:
    theme: str
    mood: list[str] = field(default_factory=list)
    subjects: list[str] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    source: str = "ai"
    theme_ar: str = ""
    theme_en: str = ""
    confidence: str = "medium"
    tafsir_source: str = ""
    tafsir_name: str = ""


def _extract_json(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise IntentError("invalid json")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise IntentError("invalid json") from exc
    if not isinstance(data, dict):
        raise IntentError("invalid json")
    return data


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        s = re.sub(r"\s+", " ", str(item or "")).strip()
        if s and s not in out:
            out.append(s)
    return out


def _query_has_sensitive(query: str) -> bool:
    words = set(re.findall(r"[a-z']+", query.lower()))
    return bool(words & visuals.SENSITIVE)


def _wording_allows_skyish(*texts: str) -> bool:
    blob = " ".join(t for t in texts if t)
    sig = visuals.analyze_wording(blob)
    return any(sig.scores.get(cat, 0) >= 70 for cat in ("night", "stars", "moon", "sky"))


def _confidence(raw: Any) -> str:
    if isinstance(raw, (int, float)):
        if raw >= 0.75:
            return "high"
        if raw >= 0.4:
            return "medium"
        return "low"
    val = str(raw or "").strip().lower()
    if val in {"high", "medium", "low"}:
        return val
    return "medium"


def sanitize_intent(raw: dict[str, Any], translation: str, *extra_text: str) -> VisualIntent:
    theme_en = re.sub(r"\s+", " ", str(raw.get("theme_en") or raw.get("theme") or "")).strip()[:160]
    theme_ar = re.sub(r"\s+", " ", str(raw.get("theme_ar") or "")).strip()[:160]
    mood = _as_str_list(raw.get("mood"))[:6]
    subjects = _as_str_list(raw.get("visual_subjects") or raw.get("subjects"))[:8]
    avoid = _as_str_list(raw.get("avoid"))[:8]
    queries: list[str] = []
    allow_skyish = _wording_allows_skyish(translation, theme_en, " ".join(subjects), *extra_text)
    for q in _as_str_list(raw.get("search_queries") or raw.get("queries")):
        low = q.lower().strip()
        if low in VAGUE_QUERIES and not (allow_skyish and "sky" in low):
            continue
        if any(m in low for m in _SKYISH_FILLER) and not allow_skyish:
            continue
        if _query_has_sensitive(q):
            continue
        if low not in {x.lower() for x in queries}:
            queries.append(q)
        if len(queries) >= 5:
            break
    if not theme_en:
        theme_en = " ".join(subjects[:3]) or "earthly landscape"
    if not queries:
        raise IntentError("no usable queries")
    conf = _confidence(raw.get("grounding_confidence") or raw.get("confidence"))
    return VisualIntent(
        theme=theme_en,
        theme_en=theme_en,
        theme_ar=theme_ar,
        mood=mood,
        subjects=subjects,
        search_queries=queries[:5],
        avoid=avoid,
        confidence=conf,
    )


def intent_to_concept(intent: VisualIntent) -> visuals.VisualConcept:
    blob = " ".join([intent.theme_en or intent.theme, *intent.subjects, *intent.search_queries])
    sig = visuals.analyze_wording(blob)
    ranked = [k for k, v in sorted(sig.scores.items(), key=lambda kv: (-kv[1], kv[0])) if v >= 40]
    category = ranked[0] if ranked else "landscape"
    keywords = tuple(
        w for w in (s.lower() for s in intent.subjects)
        if w and w not in visuals._STOP_WORDS
    ) or visuals._bank(category)[0][2]
    query = intent.search_queries[0]
    grounded = "grounded Arabic tafsir" if intent.tafsir_source else "trusted translation"
    return visuals.VisualConcept(
        category=category,
        theme=intent.theme_en or intent.theme,
        query=query,
        reason=f"Matched from {grounded} via AI visual intent.",
        keywords=keywords,
        strength=80 if intent.confidence != "low" else 40,
        family=visuals.FAMILY.get(category, category),
    )


def build_grounded_user_prompt(
    *,
    surah: int,
    ayah: int,
    surah_name: str,
    arabic: str,
    translation: str,
    tafsir: TafsirRecord | None,
    nearby: list[str] | None = None,
) -> str:
    label = f"{surah} {surah_name}".strip() if surah_name else str(surah)
    parts = [
        f"SURAH: {label}",
        f"AYAH: {ayah}",
        "",
        "ARABIC QURAN:",
        f'"""{(arabic or "").strip() or "[not available]"}"""',
        "",
    ]
    if tafsir and tafsir.available:
        parts.extend([
            f"TRUSTED ARABIC TAFSIR (source: {tafsir.source_name} / {tafsir.source_id}):",
            "Analyze this Arabic tafsir directly. Do not wait for an English rendering of it.",
            f'"""{tafsir.text}"""',
            "",
        ])
    else:
        parts.extend([
            "TRUSTED ARABIC TAFSIR:",
            "[not available — do not invent tafsir. Use only the Arabic Quran and English translation. "
            "Set grounding_confidence to low unless the visual meaning is explicit in those two texts.]",
            "",
        ])
    parts.extend([
        "TRUSTED ENGLISH TRANSLATION (supporting context only; search queries should be English):",
        f'"""{(translation or "").strip()}"""',
        "",
    ])
    nearby = [n for n in (nearby or []) if n]
    if nearby:
        parts.append("NEARBY AYAH THEMES ALREADY USED (do not copy unless this tafsir requires it):")
        parts.append("; ".join(nearby[:6]))
        parts.append("")
    parts.append("Return the JSON object now.")
    return "\n".join(parts)


def generate_ayah_intent(
    translation: str,
    *,
    surah: int,
    ayah: int,
    nearby: list[str] | None = None,
    arabic: str = "",
    surah_name: str = "",
    tafsir: TafsirRecord | None = None,
) -> VisualIntent:
    user = build_grounded_user_prompt(
        surah=surah,
        ayah=ayah,
        surah_name=surah_name,
        arabic=arabic,
        translation=translation,
        tafsir=tafsir,
        nearby=nearby,
    )
    last_err: Exception | None = None
    for _ in range(2):
        try:
            raw = complete(SYSTEM_PROMPT, user, json_object=True)
            data = _extract_json(raw)
            intent = sanitize_intent(data, translation, arabic, (tafsir.text if tafsir else ""))
            if tafsir and tafsir.available:
                intent.tafsir_source = tafsir.source_id
                intent.tafsir_name = tafsir.source_name
            else:
                if intent.confidence == "high":
                    intent.confidence = "medium"
                intent.tafsir_source = ""
                intent.tafsir_name = ""
            if intent.confidence == "low":
                raise IntentError("low grounding confidence")
            return intent
        except AiConfigError:
            raise
        except Exception as exc:
            last_err = exc
            continue
    raise IntentError(str(last_err or "intent failed"))


def intent_public(intent: VisualIntent) -> dict[str, Any]:
    return {
        "theme": intent.theme_en or intent.theme,
        "theme_ar": intent.theme_ar,
        "theme_en": intent.theme_en or intent.theme,
        "mood": intent.mood,
        "subjects": intent.subjects,
        "search_queries": intent.search_queries,
        "avoid": intent.avoid,
        "grounding_confidence": intent.confidence,
        "tafsir_source": intent.tafsir_source,
        "tafsir_name": intent.tafsir_name,
    }


def intent_debug(intent: VisualIntent, selected_query: str = "", selected_video: str = "") -> dict[str, Any]:
    return {
        "ayah": None,
        "tafsirSource": intent.tafsir_name or intent.tafsir_source or None,
        "tafsirId": intent.tafsir_source or None,
        "theme": intent.theme_en or intent.theme,
        "searchQueries": intent.search_queries,
        "selectedQuery": selected_query,
        "selectedVideo": selected_video or None,
        "groundingConfidence": intent.confidence,
    }
