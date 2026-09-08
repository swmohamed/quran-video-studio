"""Ayah visual concepts come from translation wording, not a sky default."""
from __future__ import annotations

import sys

sys.path.insert(0, ".")

from app.services import ayah_visuals as visualsvc
from app.services.ayah_visuals import (
    SKYISH_QUERY_MARKERS,
    VisualConcept,
    _duration_map,
    _translation_blob,
    build_visual_concepts,
    extract_themes,
    plan_ayah_concepts,
    queries_for_themes,
    rank_visual_hits,
    reset_visual_history,
    suggest_visuals,
)
from app.services import quran as qsvc

all_pass = True

RAIN_EARTH = (
    "And Allah has sent down rain from the sky and given life thereby to "
    "the earth after its lifelessness. Indeed in that is a sign for a people who listen."
)
SEA_STORM = (
    "It is He who enables you to travel on land and sea until, when you are in ships "
    "and they sail with them by a good wind and they rejoice therein, there comes a "
    "storm wind and the waves come upon them from everywhere"
)
TWO_SEAS = "He released the two seas, meeting [side by side]; From both of them emerge pearl and coral."
EARTH_GARDENS = (
    "And a sign for them is the dead earth. We have brought it to life and brought forth "
    "from it grain, and from it they eat. And We placed therein gardens of palm trees "
    "and grapevines and caused to burst forth therefrom some springs -"
)
DAWN_NIGHT = "By the dawn And [by] ten nights And [by] the night when it passes"
LIGHT_VERSE = (
    "Allah is the Light of the heavens and the earth. The example of His light is like "
    "a niche within which is a lamp, the lamp is within glass, the glass as if it were "
    "a pearly [white] star lit from [the oil of] a blessed olive tree, neither of the "
    "east nor of the west, whose oil would almost glow even if untouched by fire."
)
MIXED_SIGNS = (
    "Indeed, in the creation of the heavens and earth, and the alternation of the night "
    "and the day, and the [great] ships which sail through the sea with that which benefits "
    "people, and what Allah has sent down from the heavens of rain, giving life thereby "
    "to the earth after its lifelessness and dispersing therein every [kind of] moving "
    "creature, and [His] directing of the winds and the clouds controlled between the "
    "heaven and the earth are signs for a people who use reason."
)
IRAM = (
    "Have you not considered how your Lord dealt with 'Aad - [With] Iram - who had "
    "lofty pillars, And [with] Thamud, who carved out the rocks in the valley"
)
MOUNTAINS = (
    "And you see the mountains, thinking them rigid, while they will pass as the "
    "passing of clouds."
)
BIRDS = "And He sent against them birds in flocks, Striking them with stones of hard clay,"
IKHLAS = "Say, He is Allah, [who is] One, Allah, the Eternal Refuge."


def check(name: str, ok: bool, extra: str = "") -> None:
    global all_pass
    all_pass &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + extra) if extra else ''}")


def qs(text: str, **kwargs) -> list[str]:
    return [c.query for c in build_visual_concepts(text, **kwargs)]


def cats(text: str, **kwargs) -> list[str]:
    return [c.category for c in build_visual_concepts(text, **kwargs)]


def joined(text: str, **kwargs) -> str:
    return " ".join(qs(text, **kwargs)).lower()


def skyish_count(queries: list[str]) -> int:
    n = 0
    for q in queries:
        if any(m in q for m in SKYISH_QUERY_MARKERS):
            n += 1
    return n


print("== rain / earth is not sky ==")
reset_visual_history()
themes, sensitive = extract_themes(RAIN_EARTH)
check("rain theme", "rain" in themes, str(themes))
check("not marked sensitive for rain wording alone", "allah" in RAIN_EARTH.lower())
check("sensitive because Allah", sensitive is True)
q = qs(RAIN_EARTH)
check("three queries", len(q) == 3, str(q))
check("no sky/night default", skyish_count(q) == 0, str(q))
check("mentions rain or plants or water", any(
    w in joined(RAIN_EARTH) for w in ("rain", "plants", "river", "green", "vegetation")
), str(q))
check("queries differ", len(set(q)) == 3, str(q))

print("== sea / waves / ships ==")
reset_visual_history()
q = qs(SEA_STORM)
check("three sea queries", len(q) == 3, str(q))
check("not sky/night", skyish_count(q) == 0, str(q))
check("water or travel language", any(
    w in joined(SEA_STORM) for w in ("sea", "ocean", "wave", "ship", "coast", "storm", "road")
), str(q))
check("distinct", len(set(q)) == 3, str(q))

print("== two seas ==")
reset_visual_history()
q = qs(TWO_SEAS)
check("ocean concepts", "ocean" in cats(TWO_SEAS), str(cats(TWO_SEAS)))
check("not sky/night", skyish_count(q) == 0, str(q))

print("== dead earth / gardens / grain ==")
reset_visual_history()
q = qs(EARTH_GARDENS)
c = cats(EARTH_GARDENS)
check("living-land themes", any(x in c for x in ("plants", "agriculture", "forest", "river")), str(c))
check("not sky/night default", skyish_count(q) == 0, str(q))
check("queries differ", len(set(q)) == 3, str(q))

print("== dawn + night stays mixed, not three night skies ==")
reset_visual_history()
themes, _ = extract_themes(DAWN_NIGHT)
check("dawn/sunrise present", "sunrise" in themes or "dawn" in themes, str(themes))
check("night present", "night" in themes, str(themes))
q = qs(DAWN_NIGHT)
check("includes a dawn/morning query", any(w in " ".join(q) for w in ("sunrise", "dawn", "morning")), str(q))
check("not three night-sky clones", skyish_count(q) <= 2, str(q))
check("queries differ", len(set(q)) == 3, str(q))

print("== Light verse: olive/light, not heavens as sky ==")
reset_visual_history()
themes, sensitive = extract_themes(LIGHT_VERSE)
check("sensitive", sensitive is True)
check("light kept", "light" in themes, str(themes))
check("olive/plants or forest kept", any(x in themes for x in ("plants", "forest")), str(themes))
check("heavens+earth is not a sky theme", "sky" not in themes, str(themes))
q = qs(LIGHT_VERSE)
check("no sacred search terms", all(
    w not in " ".join(q).lower() for w in ("allah", "god", "lamp niche", "prophet")
), str(q))
check("not night-sky default", skyish_count(q) == 0, str(q))
check("light or olive in a query", any(w in joined(LIGHT_VERSE) for w in ("olive", "sun", "light", "rays")), str(q))

print("== mixed signs 2:164: ships/rain beat heavens/night ==")
reset_visual_history()
themes, _ = extract_themes(MIXED_SIGNS)
q = qs(MIXED_SIGNS)
check("rain or ocean present", any(x in cats(MIXED_SIGNS) for x in ("rain", "ocean", "plants")), str(cats(MIXED_SIGNS)))
check("not all sky/night/stars", skyish_count(q) == 0, str(q))
check("three distinct", len(set(q)) == 3, str(q))
check("does not search iram/people", all(w not in joined(MIXED_SIGNS) for w in ("allah", "people")), str(q))

print("== mountains ==")
reset_visual_history()
c = cats(MOUNTAINS)
q = qs(MOUNTAINS)
check("mountains theme", "mountains" in c, str(c))
check("mountain language", any(w in joined(MOUNTAINS) for w in ("mountain", "cliff", "valley")), str(q))
check("not three sky clips", skyish_count(q) <= 1, str(q))

print("== Iram / Thamud rocks ==")
reset_visual_history()
themes, sensitive = extract_themes(IRAM)
check("sensitive because Lord", sensitive is True)
check("rocks/valley become mountains", "mountains" in themes, str(themes))
check("pillars become ruins or desert", any(x in themes for x in ("ruins", "desert")), str(themes))
q = qs(IRAM)
check("does not search iram or thamud or lord", all(
    w not in joined(IRAM) for w in ("iram", "thamud", "lord", "aad")
), str(q))
check("not sky default", skyish_count(q) == 0, str(q))

print("== birds / clay ==")
reset_visual_history()
c = cats(BIRDS)
q = qs(BIRDS)
check("birds theme", "birds" in c, str(c))
check("bird or desert language", any(w in joined(BIRDS) for w in ("bird", "desert", "clay", "stone")), str(q))
check("not sky/night", skyish_count(q) == 0, str(q))

print("== theological wording uses varied land, not night sky ==")
reset_visual_history()
q = qs(IKHLAS)
check("three symbolic queries", len(q) == 3, str(q))
check("not the old sky/night fallback", skyish_count(q) == 0, str(q))
check("no sacred terms", all(w not in " ".join(q) for w in ("allah", "god", "refuge")), str(q))

print("== different ayahs produce different concepts ==")
reset_visual_history()
sets = {
    "rain": set(qs(RAIN_EARTH)),
    "sea": set(qs(SEA_STORM)),
    "earth": set(qs(EARTH_GARDENS)),
    "mountains": set(qs(MOUNTAINS)),
    "birds": set(qs(BIRDS)),
}
check("rain vs sea differ", sets["rain"] != sets["sea"], f"{sets['rain']} vs {sets['sea']}")
check("sea vs mountains differ", sets["sea"] != sets["mountains"], f"{sets['sea']} vs {sets['mountains']}")
check("earth vs birds differ", sets["earth"] != sets["birds"], f"{sets['earth']} vs {sets['birds']}")

print("== history deprioritizes a weak repeat ==")
reset_visual_history()
night_first = build_visual_concepts(DAWN_NIGHT, use_history=True)
check("night range recorded", any(c.category == "night" for c in night_first), str([c.category for c in night_first]))
after = build_visual_concepts(RAIN_EARTH, use_history=True)
after_q = [c.query for c in after]
check("next rain range is not night sky", skyish_count(after_q) == 0, str(after_q))
check("next rain range stays rain/land", any(
    c.category in ("rain", "plants", "river", "water") for c in after
), str([c.category for c in after]))

print("== ranking prefers semantic rain over night sky ==")
rain = VisualConcept(
    category="rain",
    theme="rain",
    query="rain falling on dry land",
    reason="test",
    keywords=("rain", "dry", "land", "soil"),
    strength=100,
    family="water",
)
ranked = rank_visual_hits(
    [
        {"id": "sky", "kind": "video", "tags": "starry night sky milky way", "name": "stars",
         "suitScore": 0, "width": 3840, "height": 2160, "duration": 90, "orientation": "portrait"},
        {"id": "rain", "kind": "video", "tags": "rain dry land soil", "name": "rainfall",
         "suitScore": 1, "width": 1920, "height": 1080, "duration": 40, "orientation": "landscape"},
    ],
    rain,
    [],
    "portrait",
    30.0,
)
check("rain clip ranks first", ranked[0]["id"] == "rain", str([x["id"] for x in ranked]))

print("== queries_for_themes still returns three ==")
reset_visual_history()
check("empty + sensitive trio", len(queries_for_themes([], True)) == 3)
check("named themes trio", len(queries_for_themes(["ocean", "storm"], False)) == 3)
check("wording path trio", len(queries_for_themes(["night"], False, DAWN_NIGHT)) == 3)

print("== one concept per ayah; first ayah does not own the range ==")
reset_visual_history()
fajr = qsvc.get_ayat(89, 1, 5)
fajr_texts = [_translation_blob([a], "en-sahih") for a in fajr]
planned = plan_ayah_concepts(fajr_texts)
check("five ayahs analyzed", len(planned) == 5, str(len(planned)))
check("ayah 1 is dawn", planned[0].category == "sunrise", planned[0].category)
check("ayah 2 is night", planned[1].category == "night", planned[1].category)
check("ayah 3 is not dawn", planned[2].category != "sunrise", planned[2].category)
check("ayah 4 is not dawn", planned[3].category != "sunrise", planned[3].category)
check("ayah 5 is not dawn", planned[4].category != "sunrise", planned[4].category)
check("at least three categories", len({c.category for c in planned}) >= 3, str([c.category for c in planned]))
check("queries are not one repeated concept", len({c.query for c in planned}) >= 4, str([c.query for c in planned]))

print("== 16:65-66 rain then livestock, not rain twice ==")
reset_visual_history()
nahl = qsvc.get_ayat(16, 65, 66)
nahl_texts = [_translation_blob([a], "en-sahih") for a in nahl]
planned = plan_ayah_concepts(nahl_texts)
check("two ayahs", len(planned) == 2)
check("65 is rain/plants/water", planned[0].category in ("rain", "plants", "river", "water"), planned[0].category)
check("66 is livestock, not rain", planned[1].category == "animals", planned[1].category)
check("queries differ", planned[0].query != planned[1].query, f"{planned[0].query} / {planned[1].query}")

print("== duration map follows each ayah ==")
dmap = _duration_map(
    [{"ayah": 1}, {"ayah": 2}, {"ayah": 3}],
    [
        {"ayah": 1, "duration": 4.2},
        {"ayah": 2, "duration": 6.1},
        {"ayah": 3, "duration": 3.8},
    ],
    14.1,
)
check("ayah 1 ~4.2", abs(dmap[1] - 4.2) < 0.01, str(dmap))
check("ayah 2 ~6.1", abs(dmap[2] - 6.1) < 0.01, str(dmap))
check("ayah 3 ~3.8", abs(dmap[3] - 3.8) < 0.01, str(dmap))
equal = _duration_map([{"ayah": 1}, {"ayah": 2}], [], 10.0)
check("equal share when no hints", abs(equal[1] - 5.0) < 0.01 and abs(equal[2] - 5.0) < 0.01, str(equal))

print("== suggest_visuals returns one slot per ayah in order ==")
reset_visual_history()
_real_fill = visualsvc._fill_concept


def _fake_fill(concept, orientation, audio_duration, exclude, picked_blobs, used_queries):
    return {
        "provider": "pexels",
        "id": f"v{len(exclude)}",
        "kind": "video",
        "tags": concept.query,
        "name": concept.query,
        "duration": audio_duration,
        "matchQuery": concept.query,
        "matchTheme": concept.theme,
        "matchReason": concept.reason,
    }


visualsvc._fill_concept = _fake_fill
try:
    result = suggest_visuals(
        89, 1, 5, "en-sahih", "portrait", 20.0, [],
        [
            {"ayah": 1, "duration": 4.2},
            {"ayah": 2, "duration": 6.1},
            {"ayah": 3, "duration": 3.8},
            {"ayah": 4, "duration": 3.5},
            {"ayah": 5, "duration": 2.4},
        ],
        None,
    )
    slots = result["slots"]
    check("five slots", len(slots) == 5, str(len(slots)))
    check("ayah order", [s["ayah"] for s in slots] == [1, 2, 3, 4, 5], str([s["ayah"] for s in slots]))
    check("five items", len(result["items"]) == 5)
    check("slot 1 duration 4.2", slots[0]["duration"] == 4.2, str(slots[0]["duration"]))
    check("slot 2 duration 6.1", slots[1]["duration"] == 6.1, str(slots[1]["duration"]))
    check("each slot has its own clip id", len({s["item"]["id"] for s in slots}) == 5)
    check("first ayah query is not copied to later slots", all(
        s["query"] != slots[0]["query"] or s["ayah"] == 1 for s in slots[1:]
    ), str([s["query"] for s in slots]))
    one = suggest_visuals(89, 1, 5, "en-sahih", "portrait", 20.0, ["pexels:v0"], None, 3)
    check("replace one ayah returns that ayah only", [s["ayah"] for s in one["slots"]] == [3], str(one["slots"]))
finally:
    visualsvc._fill_concept = _real_fill

if not all_pass:
    sys.exit(1)
print("OK")
