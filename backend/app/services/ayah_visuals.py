"""Ayah visual match — concepts from trusted translation wording only.

Reads the selected translation, finds concrete earthly themes already
present in that wording, and builds three distinct stock-video searches.
Does not invent meanings. Unseen / sacred subjects are never searched
as depictions. Sky and night are used only when the ayahs actually
support them — they are not a default fallback.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.services import quran as qsvc
from app.services import stock as stocksvc
from app.services.quran import QuranDataError
from app.services.stock_smart import resolution_score

# Words that must never become a stock search (depiction of the unseen or people).
SENSITIVE = {
    "allah", "god", "lord", "gods",
    "angel", "angels", "jibreel", "jibril", "gabriel", "michael", "mikail",
    "jinn", "jinns",
    "paradise", "jannah", "hell", "hellfire", "gehenna", "saqar", "jahannam",
    "throne", "kursi",
    "prophet", "prophets", "messenger", "messengers",
    "muhammad", "musa", "moses", "isa", "jesus", "nuh", "noah",
    "ibrahim", "abraham", "adam", "dawud", "david", "sulaiman", "solomon",
    "yunus", "jonah", "yusuf", "joseph", "yaqub", "jacob",
    "pharaoh", "firawn", "qarun",
    "people", "person", "persons", "nation", "nations", "tribe", "tribes",
    "man", "men", "woman", "women", "child", "children",
}

# Phrase in the translation → visual category. Longer phrases win first.
# Weight is how strongly that word supports a search (before suppressions).
_LEXICON: list[tuple[str, str, int]] = [
    ("ten nights", "night", 90),
    ("by the dawn", "sunrise", 100),
    ("by the night", "night", 95),
    ("straight path", "path", 80),
    ("grapevines", "agriculture", 92),
    ("palm trees", "forest", 90),
    ("olive tree", "plants", 92),
    ("moving creature", "animals", 78),
    ("hard clay", "desert", 80),
    ("lofty pillars", "ruins", 88),
    ("two seas", "ocean", 100),
    ("night", "night", 70),
    ("nights", "night", 70),
    ("dawn", "sunrise", 95),
    ("daybreak", "sunrise", 95),
    ("morning", "sunrise", 88),
    ("sunrise", "sunrise", 95),
    ("sunset", "sunset", 90),
    ("evening", "sunset", 70),
    ("twilight", "sunset", 80),
    ("moon", "moon", 82),
    ("stars", "stars", 80),
    ("star", "stars", 70),
    ("heavens", "sky", 15),
    ("heaven", "sky", 15),
    ("sky", "sky", 45),
    ("skies", "sky", 45),
    ("clouds", "clouds", 70),
    ("cloud", "clouds", 70),
    ("thunder", "storm", 90),
    ("lightning", "storm", 90),
    ("storm", "storm", 92),
    ("winds", "wind", 80),
    ("wind", "wind", 80),
    ("rain", "rain", 100),
    ("shower", "rain", 90),
    ("flood", "storm", 85),
    ("seas", "ocean", 95),
    ("sea", "ocean", 95),
    ("ocean", "ocean", 95),
    ("waves", "ocean", 95),
    ("wave", "ocean", 90),
    ("ships", "ocean", 95),
    ("ship", "ocean", 90),
    ("ark", "ocean", 80),
    ("rivers", "river", 92),
    ("river", "river", 92),
    ("springs", "river", 88),
    ("spring", "river", 70),
    ("stream", "river", 85),
    ("water", "water", 70),
    ("mountains", "mountains", 100),
    ("mountain", "mountains", 95),
    ("valley", "mountains", 88),
    ("valleys", "mountains", 88),
    ("rocks", "mountains", 86),
    ("rock", "mountains", 80),
    ("cliff", "mountains", 88),
    ("cliffs", "mountains", 88),
    ("earth", "earth", 48),
    ("land", "landscape", 50),
    ("ground", "landscape", 45),
    ("desert", "desert", 95),
    ("sand", "desert", 80),
    ("dunes", "desert", 90),
    ("dune", "desert", 88),
    ("dust", "desert", 72),
    ("clay", "desert", 75),
    ("forest", "forest", 92),
    ("trees", "forest", 85),
    ("tree", "forest", 80),
    ("gardens", "forest", 82),
    ("garden", "forest", 82),
    ("olive", "plants", 90),
    ("plants", "plants", 88),
    ("plant", "plants", 85),
    ("vegetation", "plants", 90),
    ("grain", "agriculture", 90),
    ("crops", "agriculture", 92),
    ("seed", "agriculture", 70),
    ("harvest", "agriculture", 85),
    ("vineyard", "agriculture", 90),
    ("grazing livestock", "animals", 95),
    ("livestock", "animals", 90),
    ("cattle", "animals", 85),
    ("milk", "animals", 72),
    ("camels", "desert", 80),
    ("camel", "desert", 80),
    ("birds", "birds", 95),
    ("bird", "birds", 90),
    ("flocks", "birds", 70),
    ("creature", "animals", 70),
    ("creatures", "animals", 72),
    ("light", "light", 60),
    ("lights", "light", 55),
    ("lamp", "light", 55),
    ("darkness", "darkness", 55),
    ("dark", "darkness", 40),
    ("shadow", "forest", 45),
    ("flame", "fire", 88),
    ("blaze", "fire", 88),
    ("burning", "fire", 80),
    ("smoke", "fire", 70),
    ("pillars", "ruins", 82),
    ("pillar", "ruins", 78),
    ("ruins", "ruins", 90),
    ("carved", "ruins", 70),
    ("city", "city", 75),
    ("cities", "city", 75),
    ("town", "city", 70),
    ("travel", "travel", 78),
    ("journey", "travel", 75),
    ("road", "path", 80),
    ("path", "path", 55),
    ("coral", "ocean", 80),
    ("pearl", "ocean", 70),
    ("straw", "agriculture", 70),
    ("sun", "sunrise", 50),
]

ATMOSPHERIC = {"sky", "night", "stars", "moon", "clouds", "darkness"}
SKYISH = {"sky", "night", "stars", "moon", "clouds", "darkness"}
SKYISH_QUERY_MARKERS = (
    "night sky", "starry", "stars", "milky way", "peaceful sky",
    "cinematic sky", "cloudy sky", "galaxy", "nebula",
)

FAMILY = {
    "rain": "water", "ocean": "water", "river": "water", "water": "water",
    "storm": "weather", "wind": "weather", "clouds": "weather",
    "mountains": "land", "desert": "land", "landscape": "land",
    "earth": "land", "path": "land", "ruins": "land", "travel": "land",
    "forest": "life", "plants": "life", "agriculture": "life",
    "animals": "life", "birds": "life",
    "sunrise": "time", "sunset": "time",
    "night": "skyish", "stars": "skyish", "moon": "skyish",
    "sky": "skyish", "darkness": "skyish",
    "light": "light", "fire": "fire", "city": "built",
}

# Specific, stock-searchable queries. Three distinct takes per category.
# Do not use generic mood lines such as "cinematic nature" or "peaceful sky".
QUERY_BANK: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {
    "rain": [
        ("rain falling on dry land", "Matches water reaching dry earth.", ("rain", "dry", "land", "soil")),
        ("green plants growing after rain", "Matches life returning after rainfall.", ("green", "plants", "rain", "growth")),
        ("rain on forest leaves", "Matches rain falling on living growth.", ("rain", "leaves", "forest")),
    ],
    "ocean": [
        ("waves crashing on rocky coast", "Matches the sea and its waves.", ("waves", "coast", "ocean", "rocky")),
        ("ships sailing on open sea", "Matches ships traveling on the sea.", ("ship", "sea", "sail", "ocean")),
        ("stormy ocean coastline", "Matches rough water along the shore.", ("storm", "ocean", "coast", "waves")),
    ],
    "river": [
        ("river flowing through valley", "Matches flowing water on land.", ("river", "valley", "flow", "water")),
        ("mountain stream waterfall", "Matches springs and running water.", ("stream", "waterfall", "mountain")),
        ("green river landscape", "Matches water giving life to the land.", ("river", "green", "landscape")),
    ],
    "water": [
        ("clear water flowing over rocks", "Matches water mentioned in the wording.", ("water", "rocks", "flow")),
        ("lake in mountain valley", "Matches still water in the land.", ("lake", "mountain", "valley")),
        ("rain falling on dry land", "Matches water reaching the earth.", ("rain", "dry", "land")),
    ],
    "mountains": [
        ("misty mountain range", "Matches mountains in the selected wording.", ("mountain", "mist", "range")),
        ("rocky cliffs and valley", "Matches rocks, cliffs, or a valley.", ("cliff", "rocky", "valley")),
        ("snow mountain landscape", "A second mountain reading of the same wording.", ("snow", "mountain", "landscape")),
    ],
    "desert": [
        ("sand dunes desert landscape", "Matches desert, sand, or dry land.", ("desert", "dunes", "sand")),
        ("rocky desert canyon", "Matches dry rock and open desert.", ("desert", "rocky", "canyon")),
        ("dry desert after rainfall", "Matches dry land that can receive water.", ("desert", "dry", "rain")),
    ],
    "forest": [
        ("sunlight through forest trees", "Matches trees or gardens in the wording.", ("forest", "trees", "sunlight")),
        ("palm trees garden oasis", "Matches palms or planted gardens.", ("palm", "garden", "trees")),
        ("lush green woodland", "Matches living growth and woodland.", ("green", "woodland", "forest")),
    ],
    "plants": [
        ("green vegetation after rain", "Matches plants and growth in the wording.", ("green", "vegetation", "plants")),
        ("olive grove sunlight", "Matches olive or orchard growth.", ("olive", "grove", "trees")),
        ("close green leaves in wind", "Matches living plants moving in air.", ("leaves", "green", "plants")),
    ],
    "agriculture": [
        ("golden grain field", "Matches grain, crops, or harvest.", ("grain", "field", "wheat")),
        ("vineyard grapevines", "Matches grapevines or planted crops.", ("vineyard", "grape", "vines")),
        ("green farmland after rain", "Matches cultivated land coming to life.", ("farmland", "green", "field")),
    ],
    "animals": [
        ("animals grazing on green landscape", "Matches creatures spread through the land.", ("animals", "grazing", "landscape")),
        ("cattle on open grassland", "Matches livestock on the earth.", ("cattle", "grassland", "field")),
        ("wildlife on open plains", "Matches living creatures in open country.", ("wildlife", "plains", "nature")),
    ],
    "birds": [
        ("birds flying over open landscape", "Matches birds mentioned in the wording.", ("birds", "flying", "landscape")),
        ("flock of birds over valley", "Matches birds in flocks.", ("flock", "birds", "valley")),
        ("birds over coastal cliffs", "A second bird reading of the same wording.", ("birds", "cliffs", "coast")),
    ],
    "sunrise": [
        ("sunrise over mountain valley", "Matches dawn or morning in the wording.", ("sunrise", "mountain", "valley")),
        ("early morning landscape light", "Matches early day light.", ("morning", "landscape", "light")),
        ("dawn over open plains", "Matches daybreak over land.", ("dawn", "plains", "sunrise")),
    ],
    "sunset": [
        ("sunset over mountain landscape", "Matches sunset or evening light.", ("sunset", "mountain", "landscape")),
        ("golden hour desert dunes", "Matches late-day light on land.", ("golden", "desert", "dunes")),
        ("sunset over ocean horizon", "Matches evening light on water.", ("sunset", "ocean", "horizon")),
    ],
    "moon": [
        ("moon over mountain landscape", "Matches the moon in the wording.", ("moon", "mountain", "landscape")),
        ("moonlight on calm water", "Matches moonlight as a night scene.", ("moonlight", "water", "moon")),
        ("full moon behind clouds", "A second moon reading of the same wording.", ("moon", "clouds")),
    ],
    "stars": [
        ("stars over mountain landscape", "Matches stars mentioned as a scene.", ("stars", "mountain")),
        ("stars over desert night", "Matches a starry night over land.", ("stars", "desert", "night")),
        ("night landscape with stars", "Matches stars over an earthly scene.", ("stars", "landscape", "night")),
    ],
    "night": [
        ("moonlight over mountain landscape", "Matches night as the ayah subject.", ("moonlight", "mountain", "night")),
        ("night forest moonlight", "Matches night over land, not a generic sky.", ("night", "forest", "moon")),
        ("stars over desert night", "Matches night when the wording is about night.", ("stars", "desert", "night")),
    ],
    "storm": [
        ("dark storm over open landscape", "Matches storm, thunder, or flood.", ("storm", "landscape", "dark")),
        ("waves crashing in a storm", "Matches storm water and rough seas.", ("storm", "waves", "ocean")),
        ("rain storm over mountains", "Matches violent weather over land.", ("rain", "storm", "mountains")),
    ],
    "wind": [
        ("tall grass blowing in wind", "Matches wind moving over the land.", ("wind", "grass", "blowing")),
        ("wind over desert dunes", "Matches wind across open ground.", ("wind", "desert", "dunes")),
        ("trees swaying in strong wind", "Matches wind in living growth.", ("wind", "trees", "swaying")),
    ],
    "fire": [
        ("campfire embers at dusk", "Matches fire or flame in the wording.", ("fire", "embers", "dusk")),
        ("wildfire smoke over hills", "Matches burning or smoke on land.", ("smoke", "hills", "fire")),
        ("lava flow rocky landscape", "A distant earthly stand-in for flame.", ("lava", "rocky", "landscape")),
    ],
    "city": [
        ("empty old city streets dawn", "Matches a town or city in the wording.", ("city", "streets", "dawn")),
        ("ancient stone city walls", "Matches a built settlement.", ("stone", "city", "walls")),
        ("distant city lights landscape", "A wide view of a settlement.", ("city", "lights", "landscape")),
    ],
    "ruins": [
        ("ancient stone ruins desert", "Matches pillars, carved rock, or ruins.", ("ruins", "stone", "desert")),
        ("carved rock canyon walls", "Matches rock carved in a valley.", ("carved", "rock", "canyon")),
        ("abandoned stone columns", "Matches lofty pillars without depicting people.", ("columns", "stone", "ruins")),
    ],
    "travel": [
        ("winding road through mountains", "Matches travel on land.", ("road", "mountains", "winding")),
        ("dirt path through hills", "Matches a journey across land.", ("path", "hills", "dirt")),
        ("empty coastal road landscape", "Matches travel by land near water.", ("road", "coastal", "landscape")),
    ],
    "path": [
        ("winding road through landscape", "Matches a path or road in the wording.", ("road", "landscape", "winding")),
        ("dirt path through hills", "Matches a way across the land.", ("path", "hills", "dirt")),
        ("empty road at dusk", "A symbolic path without depicting people.", ("road", "dusk", "empty")),
    ],
    "clouds": [
        ("clouds over mountain landscape", "Matches clouds as weather over land.", ("clouds", "mountain", "landscape")),
        ("storm clouds over plains", "Matches heavy clouds as weather.", ("storm", "clouds", "plains")),
        ("fog moving through valley", "Matches low cloud and mist on land.", ("fog", "valley", "mist")),
    ],
    "earth": [
        ("aerial green earth landscape", "Matches the earth as created land.", ("aerial", "green", "landscape")),
        ("river through forest valley", "Matches the living earth.", ("river", "forest", "valley")),
        ("desert meeting mountain range", "Matches the varied face of the earth.", ("desert", "mountain", "landscape")),
    ],
    "landscape": [
        ("open grassland landscape", "Matches land or ground in the wording.", ("grassland", "landscape", "open")),
        ("forest river valley", "A living-land reading of the same wording.", ("forest", "river", "valley")),
        ("rocky hills open country", "A dry-land reading of the same wording.", ("rocky", "hills", "landscape")),
    ],
    "sky": [
        ("clouds over mountain landscape", "The wording mentions the sky, shown over land.", ("clouds", "mountain", "landscape")),
        ("sunrise sky over valley", "A sky reading tied to land, not empty mood.", ("sunrise", "valley", "sky")),
        ("wind moving tall grass", "A grounded stand-in when sky is only weakly evidenced.", ("wind", "grass", "field")),
    ],
    "light": [
        ("sun rays through trees", "Matches light as an earthly scene.", ("sun", "rays", "trees")),
        ("olive grove sunlight", "Matches light with living growth.", ("olive", "sunlight", "grove")),
        ("soft morning light landscape", "Matches light over land, not a generic sky.", ("morning", "light", "landscape")),
    ],
    "darkness": [
        ("dark forest path", "Matches darkness as a land scene.", ("dark", "forest", "path")),
        ("empty desert at dusk", "Matches darkness without a stock night-sky clip.", ("desert", "dusk", "empty")),
        ("storm clouds over plains", "Matches dim weather, not unseen matters.", ("storm", "clouds", "plains")),
    ],
}

# Used only when the wording has no safe concrete scene. Rotated — never
# locked to sky / night / stars.
_SYMBOLIC_FALLBACK: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("winding road through landscape", "path", "Symbolic path for wording with no safe concrete scene.", ("road", "landscape")),
    ("empty desert landscape", "desert", "Symbolic open land when the theme is unseen or theological.", ("desert", "landscape")),
    ("misty mountain range", "mountains", "Symbolic firm land when no earthly object is named.", ("mountain", "mist")),
    ("calm river through valley", "river", "Symbolic water and land when the wording stays abstract.", ("river", "valley")),
    ("sunlight through forest trees", "forest", "Symbolic living growth for an unseen theme.", ("forest", "sunlight", "trees")),
    ("open grassland landscape", "landscape", "Neutral land when no concrete object is present.", ("grassland", "landscape")),
    ("tall grass blowing in wind", "wind", "Symbolic changing weather for an unseen theme.", ("grass", "wind")),
    ("rain falling on dry land", "rain", "Symbolic change on the earth, not a sky backdrop.", ("rain", "dry", "land")),
]

_SKYISH_WORDS = (
    "sky", "night", "star", "stars", "galaxy", "milky", "nebula", "aurora",
    "constellation", "moon", "moonlight",
)
_UNSUITABLE_OVERLAY = (
    "fairy", "cartoon", "anime", "frog", "person", "people", "crowd",
    "dance", "wedding", "selfie", "portrait",
)
# Do not search these unless the translation actually contains them.
_SPECIFIC_QUERY_WORDS = {
    "olive", "palm", "vineyard", "grape", "grapevines", "cattle", "coral",
    "pearl", "lava", "city", "columns", "campfire",
}
_STOP_WORDS = {
    "the", "a", "an", "on", "in", "of", "and", "or", "to", "for", "after",
    "over", "with", "from", "at", "by", "into", "through", "its", "their",
}
_WORD_RE = re.compile(r"[a-z']+")
_THEOLOGICAL_HEAVENS = re.compile(
    r"\bheavens?\b.{0,28}\bearth\b|\bearth\b.{0,28}\bheavens?\b"
)
_RAIN_FROM_SKY = re.compile(
    r"(sent down|send down|sends down|from the (?:sky|heaven|heavens)).{0,48}"
    r"\b(rain|water)\b"
    r"|\b(rain|water)\b.{0,48}from the (?:sky|heaven|heavens)"
)
_NIGHT_DAY_FORMULA = re.compile(
    r"alternation of the night and the day|night and the day|day and the night"
)
_NIGHT_SUBJECT = re.compile(
    r"\bby the night\b|\bby night\b|\bten nights\b|\bthe night when\b"
    r"|\ba sign for them is the night\b"
)
_STAR_METAPHOR = re.compile(r"as if it were a .{0,24}star|\blike a .{0,24}star")
_FIRE_SKIP = re.compile(r"untouched by fire|kindle fire|against the fire")
_HELL_FIRE = re.compile(r"\b(hell|hellfire|jahannam|blazing fire|fire of hell)\b")

_HISTORY_LOCK = threading.Lock()

# Strict size mode (used by autopost): only clips that already match the
# target orientation and are at least this big. A wide clip cropped to 9:16
# gets enlarged about 1.8x and looks soft after TikTok's re-encode.
_STRICT_MIN: contextvars.ContextVar[tuple[int, int] | None] = contextvars.ContextVar(
    "strict_min_size", default=None)


@contextlib.contextmanager
def strict_size(min_width: int, min_height: int):
    """Within this block, pick only clips in the target orientation that are at
    least min_width x min_height. If a slot finds none, it falls back to the
    usual ranking so every ayah still gets footage."""
    token = _STRICT_MIN.set((int(min_width), int(min_height)))
    try:
        yield
    finally:
        _STRICT_MIN.reset(token)


def _fits_strict(item: dict[str, Any], orientation: str | None, min_size: tuple[int, int]) -> bool:
    try:
        w, h = int(item.get("width") or 0), int(item.get("height") or 0)
    except (TypeError, ValueError):
        return False
    if not w or not h:
        return False
    target = orientation if orientation in ("portrait", "landscape", "square") else None
    if target and stocksvc.classify_orientation(w, h) != target:
        return False
    mw, mh = min_size
    if target == "landscape":
        mw, mh = max(mw, mh), min(mw, mh)
    elif target == "portrait":
        mw, mh = min(mw, mh), max(mw, mh)
    return w >= mw and h >= mh
_RECENT_QUERIES: deque[str] = deque(maxlen=12)
_RECENT_CATEGORIES: deque[str] = deque(maxlen=9)
_RECENT_FAMILIES: deque[str] = deque(maxlen=9)


@dataclass
class VisualConcept:
    category: str
    theme: str
    query: str
    reason: str
    keywords: tuple[str, ...]
    strength: int
    family: str


@dataclass
class _Signals:
    blob: str
    words: set[str]
    sensitive: bool
    scores: dict[str, int] = field(default_factory=dict)
    evidence: dict[str, list[str]] = field(default_factory=dict)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _words(text: str) -> set[str]:
    return set(_WORD_RE.findall(_norm(text)))


def _has_word(words: set[str], *cands: str) -> bool:
    return any(c in words for c in cands)


def _translation_blob(ayat: list[dict[str, Any]], translation_id: str) -> str:
    lang = "en"
    try:
        meta = qsvc.get_translation(translation_id)
        if meta.get("languageCode"):
            lang = str(meta["languageCode"])
    except QuranDataError:
        pass
    parts: list[str] = []
    for a in ayat:
        tr = a.get("translations") or {}
        text = tr.get(lang) or tr.get("en") or ""
        if text:
            parts.append(text)
    return " ".join(parts)


def reset_visual_history() -> None:
    """Clear short-term query history (tests / new session)."""
    with _HISTORY_LOCK:
        _RECENT_QUERIES.clear()
        _RECENT_CATEGORIES.clear()
        _RECENT_FAMILIES.clear()


def _record_history(concepts: list[VisualConcept]) -> None:
    with _HISTORY_LOCK:
        for c in concepts:
            _RECENT_QUERIES.append(c.query)
            _RECENT_CATEGORIES.append(c.category)
            _RECENT_FAMILIES.append(c.family)


def _recent_snapshot() -> tuple[set[str], set[str], set[str]]:
    with _HISTORY_LOCK:
        return set(_RECENT_QUERIES), set(_RECENT_CATEGORIES), set(_RECENT_FAMILIES)


def _add_score(sig: _Signals, category: str, weight: int, phrase: str) -> None:
    sig.scores[category] = sig.scores.get(category, 0) + weight
    sig.evidence.setdefault(category, [])
    if phrase not in sig.evidence[category]:
        sig.evidence[category].append(phrase)


def _apply_stories(sig: _Signals) -> None:
    """Raise scores for compound scenes that are actually in the wording."""
    w, blob = sig.words, sig.blob
    rain = _has_word(w, "rain", "shower") or "sent down from" in blob and _has_word(w, "water")
    earth = _has_word(w, "earth", "land", "ground")
    life = any(x in blob for x in ("life", "lifeless", "lifelessness", "alive", "brought it to life", "grows"))
    if rain and earth:
        _add_score(sig, "rain", 40, "rain on the earth")
        _add_score(sig, "plants", 90, "life after rain")
        if "river" not in sig.scores:
            _add_score(sig, "river", 70, "water spreading on land")
    elif earth and life:
        _add_score(sig, "plants", 85, "earth brought to life")
        if _has_word(w, "grain", "crops", "seed"):
            _add_score(sig, "agriculture", 20, "produce from the earth")

    if _has_word(w, "sea", "seas", "ocean") and _has_word(w, "ship", "ships", "sail", "ark"):
        _add_score(sig, "ocean", 25, "ships on the sea")
    if _has_word(w, "wave", "waves") and _has_word(w, "sea", "seas", "ocean", "ship", "ships"):
        _add_score(sig, "ocean", 20, "waves on the sea")
    if _has_word(w, "storm") and _has_word(w, "sea", "seas", "ocean", "wave", "waves", "wind", "winds"):
        _add_score(sig, "storm", 15, "storm at sea")

    if _has_word(w, "mountain", "mountains") and _has_word(w, "valley", "valleys", "rock", "rocks", "cliff", "cliffs"):
        _add_score(sig, "mountains", 15, "mountains and valley")

    if _has_word(w, "garden", "gardens") and _has_word(w, "palm", "grapevines", "olive", "crops", "springs"):
        _add_score(sig, "forest", 15, "planted gardens")
        _add_score(sig, "agriculture", 15, "gardens and crops")

    if _has_word(w, "travel") and _has_word(w, "land", "sea", "seas"):
        _add_score(sig, "travel", 15, "travel on land and sea")


def _suppress_formulas(sig: _Signals) -> None:
    blob = sig.blob
    if _THEOLOGICAL_HEAVENS.search(blob):
        # "heavens and the earth" is a theological pair, not a sky video request.
        sig.scores.pop("sky", None)
        sig.evidence.pop("sky", None)
    if _RAIN_FROM_SKY.search(blob):
        sig.scores.pop("sky", None)
        sig.evidence.pop("sky", None)
        if "rain" not in sig.scores and _has_word(sig.words, "rain", "water"):
            _add_score(sig, "rain", 100, "rain from the sky")
    if _NIGHT_DAY_FORMULA.search(blob) and not _NIGHT_SUBJECT.search(blob):
        if "night" in sig.scores:
            sig.scores["night"] = min(sig.scores["night"], 18)
    if _STAR_METAPHOR.search(blob):
        sig.scores.pop("stars", None)
        sig.evidence.pop("stars", None)
    if _FIRE_SKIP.search(blob) or _HELL_FIRE.search(blob):
        sig.scores.pop("fire", None)
        sig.evidence.pop("fire", None)
    # Lone "path" is usually guidance. Keep it only with road/travel/straight path.
    if sig.scores.get("path", 0) and "straight path" not in blob and not _has_word(sig.words, "road", "travel", "journey"):
        if sig.scores["path"] < 70:
            sig.scores.pop("path", None)
            sig.evidence.pop("path", None)


def analyze_wording(text: str) -> _Signals:
    blob = _norm(text)
    words = _words(blob)
    sig = _Signals(blob=blob, words=words, sensitive=bool(words & SENSITIVE))
    for phrase, category, weight in sorted(_LEXICON, key=lambda x: len(x[0]), reverse=True):
        if " " in phrase:
            hit = phrase in blob
        else:
            hit = phrase in words
        if hit:
            _add_score(sig, category, weight, phrase)
    _apply_stories(sig)
    _suppress_formulas(sig)
    return sig


def extract_themes(text: str) -> tuple[list[str], bool]:
    """Return (category keys, strongest first, used_symbolic_for_sensitive)."""
    sig = analyze_wording(text)
    ordered = [k for k, _ in sorted(sig.scores.items(), key=lambda kv: (-kv[1], kv[0])) if sig.scores[k] > 0]
    return ordered, sig.sensitive


def _theme_label(category: str, evidence: list[str]) -> str:
    if evidence:
        shown = ", ".join(evidence[:3])
        return f"{category}: {shown}"
    return category


def _bank(category: str) -> list[tuple[str, str, tuple[str, ...]]]:
    return list(QUERY_BANK.get(category) or QUERY_BANK["landscape"])


def _content_words(text: str) -> set[str]:
    return {
        w for w in _WORD_RE.findall(text)
        if w not in _STOP_WORDS and len(w) > 2
    }


def _row_fit(
    row: tuple[str, str, tuple[str, ...]],
    words: set[str],
    recent_queries: set[str],
    rotate_index: int,
    avoid: set[str] | None = None,
) -> tuple[int, int, int, int, int]:
    query, _reason, keywords = row
    qwords = _content_words(query)
    specific_missing = len((qwords & _SPECIFIC_QUERY_WORDS) - words)
    overlap = len((qwords | set(keywords)) & words)
    clash = 0
    if avoid:
        shared = len(qwords & avoid)
        clash = 1 if shared >= 2 else 0
    recent = 1 if query in recent_queries else 0
    return (specific_missing, clash, recent, -overlap, rotate_index)


def _ordered_bank(
    category: str,
    rotate: int,
    words: set[str],
    recent_queries: set[str],
    avoid: set[str] | None = None,
) -> list[tuple[str, str, tuple[str, ...]]]:
    bank = _bank(category)
    start = rotate % max(len(bank), 1)
    rotated = bank[start:] + bank[:start]
    ranked = sorted(
        enumerate(rotated),
        key=lambda pair: _row_fit(pair[1], words, recent_queries, pair[0], avoid),
    )
    return [row for _, row in ranked]


def _pick_from_bank(
    category: str,
    rotate: int,
    recent_queries: set[str],
    evidence: list[str],
    strength: int,
    words: set[str] | None = None,
    avoid: set[str] | None = None,
) -> VisualConcept:
    words = words or set()
    ordered = _ordered_bank(category, rotate, words, recent_queries, avoid)
    query, reason, keywords = ordered[0]
    return VisualConcept(
        category=category,
        theme=_theme_label(category, evidence),
        query=query,
        reason=reason,
        keywords=keywords,
        strength=strength,
        family=FAMILY.get(category, category),
    )


def _justified(category: str, score: int) -> bool:
    if score <= 0:
        return False
    if category in ATMOSPHERIC:
        # Sky/night/stars only when the ayah is actually about them.
        return score >= 70
    return score >= 40


def _symbolic_concepts(rotate: int, recent_queries: set[str], recent_families: set[str]) -> list[VisualConcept]:
    start = rotate % len(_SYMBOLIC_FALLBACK)
    pool = _SYMBOLIC_FALLBACK[start:] + _SYMBOLIC_FALLBACK[:start]
    out: list[VisualConcept] = []
    used_fam: set[str] = set()
    for query, category, reason, keywords in pool:
        fam = FAMILY.get(category, category)
        if query in recent_queries and len(out) < 2:
            continue
        if fam in recent_families and fam in used_fam:
            continue
        if fam in used_fam and len(out) < 2:
            continue
        used_fam.add(fam)
        out.append(VisualConcept(
            category=category,
            theme=f"symbolic {category}",
            query=query,
            reason=reason,
            keywords=keywords,
            strength=20,
            family=fam,
        ))
        if len(out) >= 3:
            break
    for query, category, reason, keywords in pool:
        if len(out) >= 3:
            break
        if any(c.query == query for c in out):
            continue
        out.append(VisualConcept(
            category=category,
            theme=f"symbolic {category}",
            query=query,
            reason=reason,
            keywords=keywords,
            strength=15,
            family=FAMILY.get(category, category),
        ))
    return out[:3]


def build_visual_concepts(
    text: str,
    *,
    use_history: bool = False,
    rotate: int = 0,
) -> list[VisualConcept]:
    """Three distinct visual concepts from translation wording."""
    sig = analyze_wording(text)
    recent_q, recent_c, recent_f = _recent_snapshot() if use_history else (set(), set(), set())

    ranked = [(k, v) for k, v in sorted(sig.scores.items(), key=lambda kv: (-kv[1], kv[0])) if _justified(k, v)]
    if use_history:
        # Deprioritize a category used on the previous ayah range unless it is
        # strongly evidenced in this range (score >= 85).
        def hist_key(item: tuple[str, int]) -> tuple[int, int, int, str]:
            cat, score = item
            weak_repeat = 1 if cat in recent_c and score < 85 else 0
            fam_repeat = 1 if FAMILY.get(cat, cat) in recent_f and score < 85 else 0
            return (weak_repeat, fam_repeat, -score, cat)
        ranked.sort(key=hist_key)

    concrete = [(k, v) for k, v in ranked if k not in ATMOSPHERIC]
    atmospheric = [(k, v) for k, v in ranked if k in ATMOSPHERIC]

    chosen_cats: list[tuple[str, int]] = []
    used_families: set[str] = set()

    def take(pairs: list[tuple[str, int]], limit: int) -> None:
        for cat, score in pairs:
            if len(chosen_cats) >= limit:
                return
            fam = FAMILY.get(cat, cat)
            fam_count = sum(1 for c, _ in chosen_cats if FAMILY.get(c, c) == fam)
            # Sky/night may appear once. Other families may appear twice
            # (rain + river) so a range is not forced into three sky clips.
            if fam == "skyish" and fam_count >= 1 and any(
                FAMILY.get(c, c) != "skyish" for c, _ in pairs
            ):
                continue
            if fam_count >= 2:
                continue
            chosen_cats.append((cat, score))
            used_families.add(fam)

    take(concrete, 3)
    if len(chosen_cats) < 3:
        take(atmospheric, 3)
    if len(chosen_cats) < 3:
        for cat, score in concrete + atmospheric:
            if (cat, score) in chosen_cats:
                continue
            chosen_cats.append((cat, score))
            if len(chosen_cats) >= 3:
                break

    if not chosen_cats:
        concepts = _symbolic_concepts(rotate, recent_q, recent_f)
        if use_history:
            _record_history(concepts)
        return concepts

    concepts: list[VisualConcept] = []
    if len(chosen_cats) == 1:
        cat, score = chosen_cats[0]
        rows = _ordered_bank(cat, rotate, sig.words, recent_q)
        for row in rows:
            if len(concepts) >= 3:
                break
            query, reason, keywords = row
            concepts.append(VisualConcept(
                category=cat,
                theme=_theme_label(cat, sig.evidence.get(cat, [])),
                query=query,
                reason=reason,
                keywords=keywords,
                strength=score,
                family=FAMILY.get(cat, cat),
            ))
    else:
        used_q = set(recent_q)
        avoid: set[str] = set()
        for i, (cat, score) in enumerate(chosen_cats[:3]):
            concept = _pick_from_bank(
                cat, rotate + i, used_q, sig.evidence.get(cat, []), score, sig.words, avoid,
            )
            concepts.append(concept)
            used_q.add(concept.query)
            avoid |= _content_words(concept.query)

    # Guarantee three, from unused bank rows of the strongest category.
    if len(concepts) < 3:
        cat, score = chosen_cats[0]
        for row in _bank(cat):
            if len(concepts) >= 3:
                break
            if any(c.query == row[0] for c in concepts):
                continue
            query, reason, keywords = row
            concepts.append(VisualConcept(
                category=cat,
                theme=_theme_label(cat, sig.evidence.get(cat, [])),
                query=query,
                reason=reason,
                keywords=keywords,
                strength=score,
                family=FAMILY.get(cat, cat),
            ))
    if len(concepts) < 3:
        extra = _symbolic_concepts(rotate + 3, recent_q, recent_f)
        for c in extra:
            if len(concepts) >= 3:
                break
            if any(x.query == c.query for x in concepts):
                continue
            concepts.append(c)

    concepts = concepts[:3]
    if use_history:
        _record_history(concepts)
    return concepts


def pick_visual_concept(
    text: str,
    *,
    use_history: bool = True,
    rotate: int = 0,
) -> VisualConcept:
    """One concept for a single ayah. History only records this pick."""
    concepts = build_visual_concepts(text, use_history=False, rotate=rotate)
    if not concepts:
        concepts = _symbolic_concepts(rotate, set(), set())
    recent_q, recent_c, recent_f = _recent_snapshot() if use_history else (set(), set(), set())
    chosen = concepts[0]
    picked = False
    for c in concepts:
        if c.query in recent_q:
            continue
        if c.category in recent_c and c.strength < 85:
            continue
        if c.family == "skyish" and c.family in recent_f and c.strength < 85:
            continue
        chosen = c
        picked = True
        break
    if not picked:
        for c in concepts:
            if c.query not in recent_q:
                chosen = c
                break
    if use_history:
        _record_history([chosen])
    return chosen


def plan_ayah_concepts(texts: list[str]) -> list[VisualConcept]:
    """One concept per ayah, in order, with short-term diversity."""
    return [pick_visual_concept(t, use_history=True, rotate=i) for i, t in enumerate(texts)]


def queries_for_themes(themes: list[str], sensitive: bool, text: str = "") -> list[str]:
    """Exactly three search queries. Prefer full wording when provided."""
    if text.strip():
        return [c.query for c in build_visual_concepts(text)]
    if not themes:
        return [c.query for c in _symbolic_concepts(1 if sensitive else 0, set(), set())]
    concepts: list[VisualConcept] = []
    for i, cat in enumerate(themes):
        if cat not in QUERY_BANK:
            continue
        concepts.append(_pick_from_bank(cat, i, set(), [cat], 80))
        if len(concepts) >= 3:
            break
    if len(concepts) == 1:
        return [row[0] for row in _bank(concepts[0].category)[:3]]
    if not concepts:
        return [c.query for c in _symbolic_concepts(1 if sensitive else 0, set(), set())]
    while len(concepts) < 3:
        cat = concepts[0].category
        used = {c.query for c in concepts}
        added = False
        for row in _bank(cat):
            if row[0] not in used:
                concepts.append(_pick_from_bank(cat, len(concepts), set(), [cat], 40))
                added = True
                break
        if not added:
            break
    return [c.query for c in concepts[:3]]


def _item_key(item: dict[str, Any]) -> str:
    return f"{item.get('provider')}:{item.get('id')}"


def _item_blob(item: dict[str, Any]) -> str:
    return " ".join(str(item.get(k) or "") for k in ("tags", "name", "matchQuery")).lower()


def _semantic_relevance(item: dict[str, Any], concept: VisualConcept) -> int:
    blob = _item_blob(item)
    score = 0
    for kw in concept.keywords:
        if kw and kw in blob:
            score += 3
    for word in concept.query.split():
        if len(word) > 3 and word in blob:
            score += 1
    return score


def _sky_penalty(item: dict[str, Any], concept: VisualConcept) -> int:
    if concept.category in SKYISH:
        return 0
    blob = _item_blob(item)
    noise = sum(1 for w in _SKYISH_WORDS if re.search(rf"\b{re.escape(w)}\b", blob))
    if noise and _semantic_relevance(item, concept) == 0:
        return noise + 3
    return noise


def _is_skyish_item(item: dict[str, Any], concept: VisualConcept) -> bool:
    if concept.category in SKYISH:
        return False
    return _sky_penalty(item, concept) >= 3 and _semantic_relevance(item, concept) == 0


def _tag_overlap(item: dict[str, Any], picked_blobs: list[str]) -> int:
    blob = set(_WORD_RE.findall(_item_blob(item)))
    if not blob or not picked_blobs:
        return 0
    best = 0
    for other in picked_blobs:
        other_w = set(_WORD_RE.findall(other))
        if not other_w:
            continue
        best = max(best, len(blob & other_w))
    return best


def _duration_parts(item: dict[str, Any], audio_duration: float | None) -> tuple[int, float]:
    if not (audio_duration and audio_duration > 0) or item.get("kind") != "video":
        return 0, 0.0
    dur = item.get("duration")
    if isinstance(dur, (int, float)) and dur > 0:
        if dur + 1.0 >= float(audio_duration):
            return 0, abs(float(dur) - float(audio_duration))
        return 1, float(audio_duration) - float(dur)
    return 2, 0.0


def _avoid_penalty(item: dict[str, Any], avoid: list[str] | None) -> int:
    if not avoid:
        return 0
    blob = _item_blob(item)
    return sum(1 for term in avoid if term and term.lower() in blob)


def rank_visual_hits(
    items: list[dict[str, Any]],
    concept: VisualConcept,
    picked_blobs: list[str],
    orientation: str | None,
    audio_duration: float | None,
    avoid: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Semantic relevance first, then diversity, overlay, orientation, quality, duration."""
    target = orientation if orientation in ("portrait", "landscape", "square") else None

    def key(item: dict[str, Any]) -> tuple:
        suit = item.get("suitScore")
        if not isinstance(suit, int):
            suit = 1
        orient = item.get("orientation")
        orient_pen = 0 if (not target or not orient or orient == target) else 1
        dur_bucket, dur_delta = _duration_parts(item, audio_duration)
        overlay_pen = sum(
            1 for w in _UNSUITABLE_OVERLAY
            if re.search(rf"\b{re.escape(w)}\b", _item_blob(item))
        )
        return (
            -_semantic_relevance(item, concept),
            _sky_penalty(item, concept),
            _avoid_penalty(item, avoid),
            overlay_pen,
            _tag_overlap(item, picked_blobs),
            suit,
            orient_pen,
            -resolution_score(item),
            dur_bucket,
            dur_delta,
        )

    return sorted(items, key=key)


def _duration_ok(item: dict[str, Any], need: float | None) -> bool:
    if not (need and need > 0):
        return True
    dur = item.get("duration")
    return isinstance(dur, (int, float)) and float(dur) + 0.15 >= float(need)


def _pick_ranked(
    ranked: list[dict[str, Any]],
    audio_duration: float | None,
) -> dict[str, Any] | None:
    if not ranked:
        return None
    for item in ranked:
        if _duration_ok(item, audio_duration):
            return item
    return ranked[0]


def _attach_explain(item: dict[str, Any], concept: VisualConcept) -> dict[str, Any]:
    item = dict(item)
    item["matchQuery"] = concept.query
    item["matchTheme"] = concept.theme
    item["matchReason"] = concept.reason
    return item


def _search_concept(
    concept: VisualConcept,
    orientation: str | None,
    audio_duration: float | None,
    exclude: set[str],
    picked_blobs: list[str],
    avoid: list[str] | None = None,
) -> dict[str, Any] | None:
    errors: list[str] = []
    found: list[dict[str, Any]] = []
    for provider in ("pexels", "pixabay"):
        if not stocksvc.provider_available(provider):
            continue
        try:
            items = stocksvc.search(
                provider, concept.query, orientation, "video",
                per_page=18, audio_duration=audio_duration,
            )
        except stocksvc.StockError as exc:
            errors.append(str(exc))
            continue
        for item in items:
            if _item_key(item) in exclude:
                continue
            if item.get("kind") != "video":
                continue
            if _is_skyish_item(item, concept):
                continue
            found.append(item)
    strict = _STRICT_MIN.get()
    if strict and found:
        # Strict mode: no wide clip cropped to 9:16, no small clip enlarged.
        # Nothing that fits -> None, so the caller tries other queries first.
        found = [it for it in found if _fits_strict(it, orientation, strict)]
        if not found:
            return None
    if found:
        ranked = rank_visual_hits(found, concept, picked_blobs, orientation, audio_duration, avoid)
        picked = _pick_ranked(ranked, audio_duration)
        return _attach_explain(picked, concept) if picked else None
    if errors and not stocksvc.provider_available("pexels") and not stocksvc.provider_available("pixabay"):
        raise stocksvc.StockError(errors[0])
    return None


def _fill_concept(
    concept: VisualConcept,
    orientation: str | None,
    audio_duration: float | None,
    exclude: set[str],
    picked_blobs: list[str],
    used_queries: list[str],
) -> dict[str, Any] | None:
    hit = _search_concept(concept, orientation, audio_duration, exclude, picked_blobs)
    if hit:
        return hit
    for row in _bank(concept.category):
        if row[0] in used_queries:
            continue
        alt = VisualConcept(
            category=concept.category,
            theme=concept.theme,
            query=row[0],
            reason=row[1],
            keywords=row[2],
            strength=concept.strength,
            family=concept.family,
        )
        hit = _search_concept(alt, orientation, audio_duration, exclude, picked_blobs)
        if hit:
            return hit
    for fb in _symbolic_concepts(len(used_queries) + 2, set(used_queries), {concept.family}):
        if fb.query in used_queries:
            continue
        hit = _search_concept(fb, orientation, audio_duration, exclude, picked_blobs)
        if hit:
            return hit
    if _STRICT_MIN.get():
        # No clip of the right shape and size anywhere: rather than leave this
        # ayah without footage, take the best clip the usual ranking finds.
        token = _STRICT_MIN.set(None)
        try:
            return _search_concept(concept, orientation, audio_duration, exclude, picked_blobs)
        finally:
            _STRICT_MIN.reset(token)
    return None


def _fill_intent_queries(
    queries: list[str],
    concept: VisualConcept,
    orientation: str | None,
    audio_duration: float | None,
    exclude: set[str],
    picked_blobs: list[str],
    used_queries: list[str],
    avoid: list[str] | None = None,
) -> dict[str, Any] | None:
    leftover: dict[str, Any] | None = None
    for query in queries:
        if not query or query in used_queries:
            continue
        alt = VisualConcept(
            category=concept.category,
            theme=concept.theme,
            query=query,
            reason=concept.reason,
            keywords=concept.keywords,
            strength=concept.strength,
            family=concept.family,
        )
        hit = _search_concept(alt, orientation, audio_duration, exclude, picked_blobs, avoid)
        if not hit:
            continue
        if _semantic_relevance(hit, alt) > 0 and _duration_ok(hit, audio_duration):
            return hit
        leftover = leftover or hit
    return leftover


def _ayah_visual_debug(
    *,
    ayah: int,
    tafsir: Any,
    intent: Any,
    concept: VisualConcept,
    hit: dict[str, Any] | None,
    fallback: str | None,
) -> dict[str, Any]:
    """Internal selection trace. Not shown in the normal editor UI."""
    tafsir_name = getattr(intent, "tafsir_name", None) or getattr(tafsir, "source_name", None)
    tafsir_id = getattr(intent, "tafsir_source", None) or getattr(tafsir, "source_id", None)
    selected_video = None
    if hit:
        selected_video = f"{hit.get('provider')}:{hit.get('id')}"
    return {
        "ayah": ayah,
        "tafsirSource": tafsir_name or None,
        "tafsirId": tafsir_id or None,
        "theme": getattr(intent, "theme_en", None) or getattr(intent, "theme", None) or concept.theme,
        "searchQueries": list(getattr(intent, "search_queries", None) or [concept.query]),
        "selectedQuery": (hit or {}).get("matchQuery") or concept.query,
        "selectedVideo": selected_video,
        "groundingConfidence": getattr(intent, "confidence", None),
        "fallback": fallback,
    }


def _duration_map(
    ayat: list[dict[str, Any]],
    ayah_durations: list[Any] | None,
    audio_duration: float | None,
) -> dict[int, float]:
    out: dict[int, float] = {}
    for d in ayah_durations or []:
        if isinstance(d, dict):
            ayah = int(d.get("ayah") or 0)
            dur = float(d.get("duration") or 0)
        else:
            ayah = int(getattr(d, "ayah", 0) or 0)
            dur = float(getattr(d, "duration", 0) or 0)
        if ayah >= 1 and dur > 0:
            out[ayah] = dur
    if not out and audio_duration and audio_duration > 0 and ayat:
        share = float(audio_duration) / len(ayat)
        for a in ayat:
            out[int(a["ayah"])] = share
    return out


def suggest_visuals(
    surah: int,
    from_ayah: int,
    to_ayah: int,
    translation_id: str,
    orientation: str | None,
    audio_duration: float | None,
    exclude_ids: list[str] | None = None,
    ayah_durations: list[Any] | None = None,
    replace_ayah: int | None = None,
    use_ai: bool = False,
) -> dict[str, Any]:
    ayat = qsvc.get_ayat(surah, from_ayah, to_ayah)
    if replace_ayah is not None:
        ayat = [a for a in ayat if int(a["ayah"]) == int(replace_ayah)]
        if not ayat:
            raise QuranDataError(f"Ayah {replace_ayah} is not in the selected range.")
    if not ayat:
        raise QuranDataError("No ayahs in the selected range.")
    dur_map = _duration_map(ayat, ayah_durations, audio_duration)
    exclude = {x for x in (exclude_ids or []) if x}
    used_queries: list[str] = []
    picked_blobs: list[str] = []
    slots: list[dict[str, Any]] = []
    any_sensitive = False
    used_ai = False
    nearby_themes: list[str] = []

    if use_ai:
        from app.services.ai_settings import AiConfigError, has_ai_key
        from app.services.ayah_ai_intent import (
            generate_ayah_intent,
            intent_public,
            intent_to_concept,
        )
        from app.services.tafsir import get_tafsir
        if not has_ai_key():
            raise AiConfigError("Add an AI API key to enable AI Visual Intent.", "no_key")
        try:
            surah_name = str(qsvc.get_surah(surah).get("englishName") or "")
        except QuranDataError:
            surah_name = ""
    else:
        generate_ayah_intent = None  # type: ignore[assignment]
        intent_public = None  # type: ignore[assignment]
        intent_to_concept = None  # type: ignore[assignment]
        get_tafsir = None  # type: ignore[assignment]
        surah_name = ""

    used_fallback = False
    for i, a in enumerate(ayat):
        text = _translation_blob([a], translation_id)
        if not text.strip():
            raise QuranDataError(
                f"No trusted translation text is available for ayah {a['ayah']}."
            )
        _arabic = (a.get("arabic") or "").strip()
        sensitive = analyze_wording(text).sensitive
        any_sensitive = any_sensitive or sensitive
        ayah_n = int(a["ayah"])
        ayah_dur = dur_map.get(ayah_n)
        intent = None
        tafsir = None
        source = "lexicon"
        fallback = None
        if use_ai and generate_ayah_intent is not None:
            if get_tafsir is not None:
                tafsir = get_tafsir(surah, ayah_n)
            try:
                intent = generate_ayah_intent(
                    text,
                    surah=surah,
                    ayah=ayah_n,
                    nearby=nearby_themes,
                    arabic=_arabic,
                    surah_name=surah_name,
                    tafsir=tafsir,
                )
                concept = intent_to_concept(intent)
                source = "ai"
                used_ai = True
            except Exception as exc:
                from app.services.ai_settings import AiConfigError
                if isinstance(exc, AiConfigError) and exc.code in {
                    "no_key", "invalid_key", "invalid_base_url",
                    "unsupported_protocol", "model_not_found", "rate_limited",
                }:
                    raise
                concept = pick_visual_concept(text, use_history=True, rotate=len(exclude) + i)
                fallback = "lexicon"
                used_fallback = True
        else:
            concept = pick_visual_concept(text, use_history=True, rotate=len(exclude) + i)
        hit = None
        if intent is not None:
            hit = _fill_intent_queries(
                intent.search_queries, concept, orientation, ayah_dur,
                exclude, picked_blobs, used_queries, intent.avoid,
            )
        if not hit:
            hit = _fill_concept(
                concept, orientation, ayah_dur, exclude, picked_blobs, used_queries,
            )
        slot: dict[str, Any] = {
            "ayah": ayah_n,
            "duration": ayah_dur,
            "theme": concept.theme,
            "query": concept.query,
            "reason": concept.reason,
            "category": concept.category,
            "sensitive": sensitive,
            "source": source,
            "intent": intent_public(intent) if intent is not None and intent_public else None,
            "item": None,
        }
        if _arabic:
            slot["arabic"] = _arabic
        if hit:
            hit = dict(hit)
            hit["matchAyah"] = ayah_n
            hit["matchDuration"] = ayah_dur
            exclude.add(_item_key(hit))
            used_queries.append(str(hit.get("matchQuery") or concept.query))
            picked_blobs.append(_item_blob(hit))
            slot["query"] = hit.get("matchQuery") or concept.query
            slot["theme"] = hit.get("matchTheme") or concept.theme
            slot["reason"] = hit.get("matchReason") or concept.reason
            slot["item"] = hit
        slot["debug"] = _ayah_visual_debug(
            ayah=ayah_n,
            tafsir=tafsir,
            intent=intent,
            concept=concept,
            hit=slot.get("item"),
            fallback=fallback,
        )
        if intent is not None:
            nearby_themes.append(intent.theme_en or intent.theme)
        slots.append(slot)

    items = [s["item"] for s in slots if s.get("item")]
    if used_ai and used_fallback:
        note = (
            "Each ayah was grounded independently. Some used AI visual intent from trusted "
            "Arabic tafsir; others used the existing smart match."
        )
    elif used_fallback:
        note = (
            "AI visual intent was unavailable, so each ayah used the existing smart match. "
            "Video creation can continue."
        )
    elif used_ai:
        note = (
            "Each ayah was grounded in trusted Arabic tafsir, then given its own AI visual "
            "intent and a matching stock clip. Unseen or sacred subjects stay symbolic."
            if any_sensitive else
            "Each ayah was grounded in trusted Arabic tafsir, then given its own AI visual "
            "intent. No extra meaning was added."
        )
    else:
        note = (
            "Each ayah is matched from its own translation wording. "
            "Unseen or sacred subjects are shown as nature and land, not depictions."
            if any_sensitive else
            "Each ayah is matched from its own translation wording. No extra meaning was added."
        )
    return {
        "slots": slots,
        "themes": [s["category"] for s in slots],
        "queries": [s["query"] for s in slots],
        "items": items,
        "explanations": [
            {"theme": s["theme"], "query": s["query"], "reason": s["reason"], "ayah": s["ayah"]}
            for s in slots
        ],
        "sensitive": any_sensitive,
        "note": note,
        "range": {"surah": surah, "fromAyah": from_ayah, "toAyah": to_ayah},
    }
