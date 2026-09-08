"""Style + category + trait background sets. Not connected to ayah meaning."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from app.services import stock as stocksvc
from app.services.ai_settings import AiConfigError, has_ai_key
from app.services.stock_smart import resolution_score

STYLES = ("nature", "symbolic", "mixed")
DEFAULT_TRAITS = ("clean_frame", "not_literal", "not_distracting")

BUSY = (
    "crowd", "crowds", "interview", "dialogue", "talking", "speaking",
    "dance", "dancing", "party", "concert", "festival", "wedding",
    "sport", "soccer", "football", "action", "fight", "explosion",
    "selfie", "vlog", "cartoon", "anime", "logo", "workout",
    "close up face", "close-up face", "portrait",
)
NATURE_PEOPLE = ("person", "people", "man", "woman", "walking", "hiker", "crowd")
OVERLAY_NOISE = ("text", "subtitle", "caption", "logo", "watermark")
LITERAL = ("acting", "actor", "dialogue", "interview", "story", "drama")
CALM = ("calm", "peaceful", "slow", "gentle", "mist", "fog", "cinematic", "still")
MOODY = ("moody", "dark", "fog", "mist", "night", "silhouette", "overcast")
_WORD_RE = re.compile(r"[a-z']+")


def _tiktok_vertical_query(query: str) -> str:
    """Keep a stock query semantically useful while steering TikTok sets upright.

    Stock providers receive the portrait filter separately. Removing landscape
    language here prevents it from competing with that filter, and the concise
    vertical cue improves metadata matching without adding a generic video
    search term.
    """
    cleaned = re.sub(r"\b(?:landscape|wide)\b", "", query, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if "vertical" not in cleaned.lower() and "portrait" not in cleaned.lower():
        cleaned = f"vertical {cleaned}"
    return cleaned


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    group: str
    words: tuple[str, ...]
    shots: tuple[str, str, str]


NATURE_CATEGORIES: tuple[Category, ...] = (
    Category("ocean", "Ocean", "nature", ("ocean", "sea", "wave", "waves"),
             ("calm ocean waves", "open cinematic sea", "slow ocean horizon")),
    Category("mountains", "Mountains", "nature", ("mountain", "mountains", "valley"),
             ("cinematic foggy mountains", "peaceful mountain valley", "calm mountain lake")),
    Category("forest", "Forest", "nature", ("forest", "woodland", "trees"),
             ("cinematic misty forest", "peaceful woodland", "sunlight through forest trees")),
    Category("rain", "Rain", "nature", ("rain", "rainfall"),
             ("gentle rain on landscape", "calm cinematic rain", "rain on forest leaves")),
    Category("desert", "Desert", "nature", ("desert", "dune", "dunes"),
             ("cinematic desert dunes", "peaceful desert landscape", "desert horizon")),
    Category("fog", "Fog", "nature", ("fog", "foggy", "mist", "misty"),
             ("fog moving through valley", "cinematic misty landscape", "low fog over land")),
    Category("lake", "Lake", "nature", ("lake", "still water"),
             ("calm mountain lake", "peaceful lake reflection", "still lake landscape")),
    Category("coast", "Coast", "nature", ("coast", "coastline", "shore", "cliffs"),
             ("peaceful cinematic coastline", "rocky coastline", "sea cliffs")),
    Category("clouds", "Clouds", "nature", ("cloud", "clouds", "overcast"),
             ("slow clouds over landscape", "cinematic cloudy sky land", "overcast mountain clouds")),
    Category("sunset", "Sunset", "nature", ("sunset", "dusk", "golden"),
             ("cinematic sunset landscape", "calm sunset horizon", "quiet dusk land")),
    Category("sunrise", "Sunrise", "nature", ("sunrise", "dawn"),
             ("cinematic sunrise landscape", "dawn over open land", "soft sunrise valley")),
)

SYMBOLIC_CATEGORIES: tuple[Category, ...] = (
    Category("walking", "Walking", "symbolic", ("walk", "walking"),
             ("slow cinematic walking", "person walking alone", "slow motion walking")),
    Category("silhouette", "Silhouette", "symbolic", ("silhouette", "silhouettes"),
             ("cinematic silhouette", "landscape silhouette", "foggy silhouette")),
    Category("path", "Path / Road", "symbolic", ("path", "road", "trail"),
             ("dark moody path", "empty cinematic road", "quiet trail landscape")),
    Category("dark_cinematic", "Dark Cinematic", "symbolic", ("dark", "cinematic", "moody"),
             ("dark cinematic landscape", "moody cinematic scene", "low light cinematic land")),
    Category("moody_human", "Moody Human Scenes", "symbolic", ("figure", "person", "silhouette"),
             ("distant figure cinematic", "moody person walking", "contemplative silhouette")),
    Category("slow_movement", "Slow Movement", "symbolic", ("slow", "slow motion"),
             ("slow cinematic movement", "slow motion landscape", "unhurried cinematic scene")),
    Category("reflection", "Reflection / Contemplation", "symbolic", ("reflection", "reflective", "contemplative"),
             ("reflective cinematic landscape", "calm contemplative scene", "still water reflection")),
    Category("distant_people", "Distant People", "symbolic", ("distant", "figure", "silhouette"),
             ("distant person cinematic", "far figure on landscape", "wide shot lone figure")),
    Category("minimal", "Minimal Cinematic Scenes", "symbolic", ("minimal", "empty", "wide"),
             ("minimal cinematic landscape", "empty wide cinematic frame", "simple cinematic scene")),
)

TRAITS: tuple[dict[str, str], ...] = (
    {"id": "calm_symbolic", "label": "Calm Symbolic"},
    {"id": "moody", "label": "Moody Background"},
    {"id": "clean_frame", "label": "Clean Frame for Quran Text"},
    {"id": "not_literal", "label": "Not Literal"},
    {"id": "not_distracting", "label": "Not Distracting"},
)

_CATS = {c.id: c for c in (*NATURE_CATEGORIES, *SYMBOLIC_CATEGORIES)}

# Known coherent combinations. Keys are frozensets of category ids.
COMPOSED: dict[frozenset[str], tuple[tuple[str, str, str], ...]] = {
    frozenset({"mountains", "fog"}): (
        ("cinematic foggy mountains", "Foggy mountains", "The same range, wrapped in weather."),
        ("peaceful misty valley", "Misty valley", "A quieter cut that stays in the mountains."),
        ("mountain lake fog", "Mountain lake fog", "Still water in the same cool grade."),
    ),
    frozenset({"ocean", "coast", "sunset"}): (
        ("calm ocean sunset", "Ocean sunset", "Slow water in late light."),
        ("cinematic rocky coastline", "Rocky coastline", "The same shore, closer and still calm."),
        ("peaceful sea cliffs sunset", "Sea cliffs sunset", "Cliffs that keep the sunset coast."),
    ),
    frozenset({"ocean", "coast"}): (
        ("peaceful cinematic coastline", "Coastline", "Wide shore with slow water."),
        ("calm ocean waves", "Ocean waves", "The same sea, closer."),
        ("rocky coast aerial", "Rocky coast", "A third beat on the same shore."),
    ),
    frozenset({"forest", "rain"}): (
        ("cinematic rainy forest", "Rainy forest", "Rain inside the trees."),
        ("calm forest rain", "Forest rain", "A gentler cut of the same woods."),
        ("misty woodland after rain", "Woodland rain", "Wet forest that stays quiet."),
    ),
    frozenset({"walking", "silhouette"}): (
        ("cinematic silhouette walking", "Silhouette walk", "A distant walk, not a close face."),
        ("slow walking silhouette landscape", "Slow walk", "The same figure, unhurried."),
        ("foggy path silhouette", "Foggy path", "The way they walk, still symbolic."),
    ),
    frozenset({"walking", "silhouette", "dark_cinematic"}): (
        ("cinematic silhouette walking", "Silhouette walk", "Distant motion, not a close face."),
        ("slow motion walking alone", "Slow walk", "The same lone figure, unhurried."),
        ("dark moody path", "Moody path", "The path they are on, still symbolic."),
    ),
    frozenset({"path", "slow_movement", "reflection"}): (
        ("slow cinematic empty road", "Slow road", "An empty path with time to think."),
        ("reflective path landscape", "Reflective path", "The same quiet way, wider."),
        ("contemplative cinematic trail", "Contemplative trail", "A last beat that stays on the path."),
    ),
    frozenset({"forest", "rain", "reflection"}): (
        ("rainy forest cinematic", "Rainy forest", "Wet woods as the first beat."),
        ("contemplative forest path", "Forest path", "A quiet way through the same trees."),
        ("calm reflective woodland rain", "Reflective woodland", "Still rain that holds the set."),
    ),
    frozenset({"mountains", "fog", "silhouette"}): (
        ("cinematic silhouette mountains", "Mountain silhouette", "A distant shape against the range."),
        ("foggy mountain path", "Foggy path", "A way through the same weather."),
        ("misty mountain valley", "Misty valley", "The land opens, still cool and slow."),
    ),
    frozenset({"mountains", "fog", "silhouette", "slow_movement"}): (
        ("slow cinematic silhouette mountains", "Slow mountain silhouette", "Unhurried figure and land."),
        ("foggy mountain path", "Foggy path", "The same weather, now a way."),
        ("misty mountain valley slow", "Misty valley", "A wide last beat in the fog."),
    ),
    frozenset({"desert", "sunset"}): (
        ("cinematic desert sunset", "Desert sunset", "Warm light on open sand."),
        ("sunset over desert dunes", "Sunset dunes", "The same desert, closer."),
        ("calm dusk desert landscape", "Dusk desert", "A quieter evening cut."),
    ),
    frozenset({"lake", "fog"}): (
        ("foggy lake cinematic", "Foggy lake", "Still water in low cloud."),
        ("misty lake reflection", "Lake reflection", "The same water, quieter."),
        ("calm fog over lake", "Lake fog", "Weather sitting on the water."),
    ),
}

STYLE_REFINE_PROMPT = """You refine stock-video search queries for Quran Video Studio backgrounds.

You only improve visual-style search terms for Pexels and Pixabay.

Do not mention Quran, ayahs, tafsir, translation, religion, or meaning.
Do not invent a theme from scripture.

Use only the supplied style, categories, and visual traits.

Return JSON only:
{"queries":["...","...","..."]}

Exactly 3 English queries that form ONE coherent set.
Keep them concrete, cinematic, and searchable.
Prefer calm movement and frames with clean space for text overlay.
"""


def catalog() -> dict[str, Any]:
    return {
        "styles": [
            {"id": "nature", "label": "Nature"},
            {"id": "symbolic", "label": "Symbolic / Cinematic"},
            {"id": "mixed", "label": "Mixed"},
        ],
        "categories": {
            "nature": [{"id": c.id, "label": c.label} for c in NATURE_CATEGORIES],
            "symbolic": [{"id": c.id, "label": c.label} for c in SYMBOLIC_CATEGORIES],
            "mixed": (
                [{"id": c.id, "label": c.label, "group": "nature"} for c in NATURE_CATEGORIES]
                + [{"id": c.id, "label": c.label, "group": "symbolic"} for c in SYMBOLIC_CATEGORIES]
            ),
        },
        "traits": list(TRAITS),
        "defaultTraits": list(DEFAULT_TRAITS),
    }


def reset_set_history() -> None:
    return None


def normalize_style(style: str) -> str:
    key = (style or "nature").strip().lower().replace(" ", "_").replace("-", "_")
    if key in {"dark", "cinematic", "darkcinematic", "dark_cinematic", "symbolic_cinematic"}:
        return "symbolic"
    if key not in STYLES:
        return "nature"
    return key


def allowed_category_ids(style: str) -> set[str]:
    style = normalize_style(style)
    if style == "nature":
        return {c.id for c in NATURE_CATEGORIES}
    if style == "symbolic":
        return {c.id for c in SYMBOLIC_CATEGORIES}
    return {c.id for c in (*NATURE_CATEGORIES, *SYMBOLIC_CATEGORIES)}


def normalize_categories(style: str, categories: list[str] | None) -> list[str]:
    allowed = allowed_category_ids(style)
    seen: list[str] = []
    for raw in categories or []:
        cid = str(raw or "").strip().lower().replace(" ", "_").replace("-", "_")
        aliases = {"path_road": "path", "path/road": "path"}
        cid = aliases.get(cid, cid)
        if cid in allowed and cid not in seen:
            seen.append(cid)
    if seen:
        return seen
    style = normalize_style(style)
    if style == "symbolic":
        return ["walking", "silhouette"]
    if style == "mixed":
        return ["mountains", "fog", "silhouette"]
    return ["mountains"]


def normalize_traits(traits: list[str] | None, *, apply_defaults: bool) -> list[str]:
    valid = {t["id"] for t in TRAITS}
    if traits is None and apply_defaults:
        return list(DEFAULT_TRAITS)
    seen: list[str] = []
    for raw in traits or []:
        tid = str(raw or "").strip().lower().replace(" ", "_").replace("-", "_")
        aliases = {
            "calm": "calm_symbolic",
            "moody_background": "moody",
            "clean_frame_for_quran_text": "clean_frame",
        }
        tid = aliases.get(tid, tid)
        if tid in valid and tid not in seen:
            seen.append(tid)
    return seen


def _item_key(item: dict[str, Any]) -> str:
    return f"{item.get('provider')}:{item.get('id')}"


def _blob(item: dict[str, Any]) -> str:
    return " ".join(str(item.get(k) or "") for k in ("tags", "name", "matchQuery")).lower()


def _words(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall((text or "").lower()) if len(w) > 2}


def _has_any(blob: str, terms: tuple[str, ...]) -> int:
    hits = 0
    for term in terms:
        if " " in term:
            if term in blob:
                hits += 1
        elif len(term) <= 3:
            if re.search(rf"\b{re.escape(term)}\b", blob):
                hits += 1
        elif term in blob:
            hits += 1
    return hits


def _unique_phrase(parts: list[str]) -> str:
    used: list[str] = []
    seen: set[str] = set()
    for part in parts:
        for word in _WORD_RE.findall(part.lower()):
            if word in seen or len(word) < 3:
                continue
            seen.add(word)
            used.append(word)
    return " ".join(used)


def build_plan(
    style: str,
    categories: list[str] | None = None,
    traits: list[str] | None = None,
    rotate: int = 0,
) -> dict[str, Any]:
    style = normalize_style(style)
    cats = normalize_categories(style, categories)
    trait_ids = normalize_traits(traits, apply_defaults=traits is None)
    key = frozenset(cats)
    if key in COMPOSED:
        triples = list(COMPOSED[key])
    elif len(cats) == 1:
        cat = _CATS[cats[0]]
        triples = [
            (cat.shots[0], cat.label, f"A wide {cat.label.lower()} beat."),
            (cat.shots[1], cat.label, f"A calmer {cat.label.lower()} cut."),
            (cat.shots[2], cat.label, f"A third {cat.label.lower()} shot in the same set."),
        ]
    else:
        triples = []
        for i in range(3):
            bits = [_CATS[cid].shots[i] for cid in cats if cid in _CATS]
            query = _unique_phrase(["cinematic", *bits])
            label = " / ".join(_CATS[cid].label for cid in cats[:3] if cid in _CATS)
            triples.append((query, label, "A coherent cut from the selected categories."))

    if rotate:
        shift = rotate % 3
        triples = triples[shift:] + triples[:shift]
        alts = ("calm", "cinematic", "peaceful")
        triples = [
            (f"{alts[rotate % 3]} {q}" if alts[rotate % 3] not in q else q, theme, reason)
            for q, theme, reason in triples
        ]

    queries: list[str] = []
    clips: list[tuple[str, str, str]] = []
    for query, theme, reason in triples:
        q = query
        if "calm_symbolic" in trait_ids and not any(w in q for w in ("calm", "peaceful", "slow")):
            q = f"calm {q}"
        if "moody" in trait_ids and "moody" not in q and "dark" not in q:
            q = f"moody {q}"
        if "slow_movement" in cats and "slow" not in q:
            q = f"slow {q}"
        q = re.sub(r"\s+", " ", q).strip()
        queries.append(q)
        clips.append((q, theme, reason))
    family = "+".join(cats)
    label = " + ".join(_CATS[c].label for c in cats if c in _CATS)
    return {
        "style": style,
        "categories": cats,
        "traits": trait_ids,
        "family": family,
        "label": label,
        "queries": queries,
        "clips": clips,
    }


def style_queries(style: str, rotate: int = 0, prefer_id: str | None = None) -> tuple[dict[str, Any], list[str]]:
    cats = prefer_id.split("+") if prefer_id else None
    plan = build_plan(style, cats, list(DEFAULT_TRAITS), rotate)
    pack = {"id": plan["family"], "label": plan["label"], "mood": style, "clips": plan["clips"]}
    return pack, plan["queries"]


def pick_pack(style: str, rotate: int = 0, prefer_id: str | None = None) -> dict[str, Any]:
    pack, _ = style_queries(style, rotate, prefer_id)
    return pack


def refine_style_queries(
    style: str,
    seeds: list[str],
    pack_label: str,
    categories: list[str] | None = None,
    traits: list[str] | None = None,
) -> list[str] | None:
    """Optional AI pass: rewrite style queries only. Never receives Quran text."""
    if not has_ai_key():
        return None
    from app.services.ai_client import complete

    user = (
        f"STYLE: {normalize_style(style)}\n"
        f"CATEGORIES: {', '.join(categories or []) or pack_label}\n"
        f"TRAITS: {', '.join(traits or [])}\n"
        f"SEED QUERIES:\n- " + "\n- ".join(seeds) + "\n"
        "Rewrite these into 3 better stock-video queries for the same visual set.\n"
        "Keep the environments related. Return JSON only."
    )
    try:
        raw = complete(STYLE_REFINE_PROMPT, user, json_object=True)
    except AiConfigError:
        raise
    except Exception:
        return None
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    queries: list[str] = []
    for item in data.get("queries") or []:
        q = re.sub(r"\s+", " ", str(item or "")).strip()
        low = q.lower()
        if not q:
            continue
        if any(w in low for w in ("quran", "ayah", "tafsir", "surah", "allah", "verse")):
            continue
        if low not in {x.lower() for x in queries}:
            queries.append(q)
        if len(queries) >= 3:
            break
    return queries if len(queries) == 3 else None


def _duration_ok(item: dict[str, Any], need: float | None) -> bool:
    if not (need and need > 0):
        return True
    dur = item.get("duration")
    return isinstance(dur, (int, float)) and float(dur) + 0.15 >= float(need)


def _style_score(item: dict[str, Any], style: str, categories: list[str]) -> int:
    blob = _blob(item)
    people = _has_any(blob, NATURE_PEOPLE)
    allow_people = any(c in categories for c in ("walking", "silhouette", "moody_human", "distant_people"))
    if style == "nature" and not allow_people:
        return -people
    if "crowd" in blob or "interview" in blob or "portrait" in blob:
        return -3
    if ("close up" in blob or "close-up" in blob) and allow_people:
        return -2
    return 0


def _category_score(item: dict[str, Any], categories: list[str]) -> int:
    blob = _blob(item)
    score = 0
    for cid in categories:
        cat = _CATS.get(cid)
        if not cat:
            continue
        score += _has_any(blob, cat.words)
    return score


def _trait_penalties(item: dict[str, Any], traits: list[str]) -> int:
    blob = _blob(item)
    pen = 0
    if "not_distracting" in traits:
        pen += _has_any(blob, BUSY)
    if "clean_frame" in traits:
        pen += _has_any(blob, OVERLAY_NOISE)
    if "not_literal" in traits:
        pen += _has_any(blob, LITERAL)
    if "calm_symbolic" in traits:
        pen += 0 if _has_any(blob, CALM) else 1
        pen += _has_any(blob, ("action", "fast", "sport"))
    if "moody" in traits:
        pen += 0 if _has_any(blob, MOODY) else 1
    return pen


def _compat(item: dict[str, Any], picked_blobs: list[str]) -> int:
    if not picked_blobs:
        return 0
    words = _words(_blob(item))
    if not words:
        return 0
    best = 0
    for other in picked_blobs:
        best = max(best, len(words & _words(other)))
    return best


def rank_set_hits(
    items: list[dict[str, Any]],
    *,
    style: str,
    query: str,
    orientation: str | None,
    need_dur: float | None,
    picked_blobs: list[str],
    categories: list[str] | None = None,
    traits: list[str] | None = None,
) -> list[dict[str, Any]]:
    style = normalize_style(style)
    cats = list(categories or [])
    trait_ids = list(traits or DEFAULT_TRAITS)
    target = orientation if orientation in ("portrait", "landscape", "square") else None

    def key(item: dict[str, Any]) -> tuple:
        blob = _blob(item)
        query_hit = -sum(1 for w in _words(query) if w in blob)
        orient = item.get("orientation")
        orient_pen = 0 if (not target or not orient or orient == target) else 1
        dur_ok = 0 if _duration_ok(item, need_dur) else 1
        return (
            -_style_score(item, style, cats),
            -_category_score(item, cats),
            _trait_penalties(item, trait_ids),
            -_compat(item, picked_blobs) if picked_blobs else 0,
            query_hit,
            -resolution_score(item),
            orient_pen,
            _has_any(blob, OVERLAY_NOISE),
            _has_any(blob, BUSY),
            dur_ok,
        )

    return sorted(items, key=key)


def _search_query(
    query: str,
    orientation: str | None,
    need_dur: float | None,
    exclude: set[str],
) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    errors: list[str] = []
    for provider in ("pexels", "pixabay"):
        if not stocksvc.provider_available(provider):
            continue
        try:
            items = stocksvc.search(
                provider, query, orientation, "video",
                per_page=16, audio_duration=need_dur,
            )
        except stocksvc.StockError as exc:
            errors.append(str(exc))
            continue
        for item in items:
            if item.get("kind") != "video":
                continue
            if _item_key(item) in exclude:
                continue
            found.append(item)
    if not found and errors and not stocksvc.provider_available("pexels") and not stocksvc.provider_available("pixabay"):
        raise stocksvc.StockError(errors[0])
    return found


def _pick_for_query(
    query: str,
    style: str,
    orientation: str | None,
    need_dur: float | None,
    exclude: set[str],
    picked_blobs: list[str],
    categories: list[str] | None = None,
    traits: list[str] | None = None,
    strict_orientation: bool = False,
) -> dict[str, Any] | None:
    hits = _search_query(query, orientation, need_dur, exclude)
    if strict_orientation and orientation:
        # Pixabay's video endpoint does not offer an orientation filter. Do
        # not quietly substitute a horizontal clip into a vertical TikTok set.
        hits = [item for item in hits if item.get("orientation") in (None, orientation)]
    if not hits:
        return None
    ranked = rank_set_hits(
        hits, style=style, query=query, orientation=orientation,
        need_dur=need_dur, picked_blobs=picked_blobs,
        categories=categories, traits=traits,
    )
    for item in ranked:
        if _duration_ok(item, need_dur):
            return item
    return ranked[0]


def suggest_background_set(
    style: str,
    orientation: str | None,
    audio_duration: float | None,
    exclude_ids: list[str] | None = None,
    replace_index: int | None = None,
    family_id: str | None = None,
    rotate: int = 0,
    use_ai: bool = False,
    categories: list[str] | None = None,
    traits: list[str] | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    if family_id and not categories:
        categories = [p for p in family_id.split("+") if p]
    plan = build_plan(style, categories, traits, rotate)
    style = plan["style"]
    queries = list(plan["queries"])
    tiktok_vertical = platform == "tiktok"
    if tiktok_vertical:
        queries = [_tiktok_vertical_query(query) for query in queries]
    source = "style"
    if use_ai:
        try:
            refined = refine_style_queries(
                style, queries, plan["label"], plan["categories"], plan["traits"],
            )
        except Exception:
            refined = None
        if refined:
            queries = refined
            source = "ai-refine"
    if tiktok_vertical:
        # Keep the platform's portrait preference after an optional AI rewrite.
        queries = [_tiktok_vertical_query(query) for query in queries]

    share = None
    if audio_duration and audio_duration > 0:
        share = float(audio_duration) / 3.0

    exclude = {x for x in (exclude_ids or []) if x}
    picked_blobs: list[str] = []
    clips: list[dict[str, Any]] = []
    indexes = [int(replace_index)] if replace_index is not None else [0, 1, 2]

    if replace_index is not None and not (0 <= int(replace_index) <= 2):
        raise ValueError("replaceIndex must be 0, 1, or 2.")

    for i in indexes:
        query, theme, reason = plan["clips"][i]
        if i < len(queries):
            query = queries[i]
        item = _pick_for_query(
            query, style, orientation, share, exclude, picked_blobs,
            plan["categories"], plan["traits"], strict_orientation=tiktok_vertical,
        )
        clip: dict[str, Any] = {
            "index": i,
            "query": query,
            "theme": theme,
            "reason": (
                f"{reason} Vertical framing is preferred for TikTok."
                if tiktok_vertical else reason
            ),
            "duration": share,
            "item": None,
        }
        if item:
            item = dict(item)
            item["matchQuery"] = query
            item["matchTheme"] = theme
            item["matchReason"] = reason
            item["matchDuration"] = share
            exclude.add(_item_key(item))
            picked_blobs.append(_blob(item))
            clip["item"] = item
        clips.append(clip)

    items = [c["item"] for c in clips if c.get("item")]
    missing = 3 - len(items) if replace_index is None else 0
    if missing:
        note = f"Found {len(items)} of 3 clips for {plan['label']}. Search again for another set."
    else:
        note = f"{plan['label']}: three related clips from the selected style and categories."
    if source == "ai-refine":
        note += " Search words were refined for this visual style only."
    if tiktok_vertical:
        note += " TikTok-ready: portrait clips with calm movement and clear space for the verse."

    return {
        "style": style,
        "family": plan["family"],
        "label": plan["label"],
        "mood": style,
        "categories": plan["categories"],
        "traits": plan["traits"],
        "note": note,
        "source": source,
        "queries": [c["query"] for c in clips],
        "clips": clips,
        "items": items,
    }
