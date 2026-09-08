"""Style + category + trait sets are not tied to ayah meaning."""
from __future__ import annotations

import sys

sys.path.insert(0, ".")

from app.services.background_sets import (
    STYLE_REFINE_PROMPT,
    build_plan,
    catalog,
    normalize_style,
    pick_pack,
    rank_set_hits,
    refine_style_queries,
    reset_set_history,
    suggest_background_set,
)

all_pass = True


def check(name: str, ok: bool, extra: str = "") -> None:
    global all_pass
    all_pass &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' -- ' + extra) if extra else ''}")


print("== catalog is user-facing ==")
cat = catalog()
nat_ids = {c["id"] for c in cat["categories"]["nature"]}
sym_ids = {c["id"] for c in cat["categories"]["symbolic"]}
check("nature has ocean and mountains", {"ocean", "mountains", "fog", "sunset"} <= nat_ids)
check("symbolic has walking and silhouette", {"walking", "silhouette", "path", "dark_cinematic"} <= sym_ids)
check("default traits include clean frame", "clean_frame" in cat["defaultTraits"])
check("styles include symbolic not dark_cinematic", [s["id"] for s in cat["styles"]] == ["nature", "symbolic", "mixed"])

print("== aliases and defaults ==")
check("dark cinematic alias", normalize_style("Dark Cinematic") == "symbolic")
check("cinematic alias", normalize_style("cinematic") == "symbolic")
plain = build_plan("nature")
check("nature default is mountains", plain["categories"] == ["mountains"], str(plain["categories"]))
check("nature default queries stay in mountains", all("mountain" in q for q in plain["queries"]), str(plain["queries"]))
check("default traits applied", set(plain["traits"]) == {"clean_frame", "not_literal", "not_distracting"})
sym = build_plan("symbolic")
check("symbolic default walking+silhouette", set(sym["categories"]) == {"walking", "silhouette"}, str(sym["categories"]))
mix = build_plan("mixed")
check("mixed default is planned", mix["categories"] == ["mountains", "fog", "silhouette"], str(mix["categories"]))

print("== composed category queries ==")
mf = build_plan("nature", ["mountains", "fog"], ["clean_frame"])
check(
    "mountains+fog",
    mf["queries"][0] == "cinematic foggy mountains"
    and "misty valley" in mf["queries"][1]
    and "mountain lake fog" in mf["queries"][2],
    str(mf["queries"]),
)
ocs = build_plan("nature", ["ocean", "coast", "sunset"], [])
check(
    "ocean+coast+sunset",
    "ocean sunset" in ocs["queries"][0]
    and "coastline" in ocs["queries"][1]
    and "cliffs" in ocs["queries"][2],
    str(ocs["queries"]),
)
walk = build_plan("symbolic", ["walking", "silhouette", "dark_cinematic"], ["moody"])
check(
    "walking+silhouette+dark",
    "silhouette walking" in walk["queries"][0]
    and "walking" in walk["queries"][1]
    and "path" in walk["queries"][2],
    str(walk["queries"]),
)
check("moody trait prefixes query", any("moody" in q or "dark" in q for q in walk["queries"]), str(walk["queries"]))
rain = build_plan("mixed", ["forest", "rain", "reflection"], ["calm_symbolic"])
check(
    "mixed forest+rain+reflection",
    "rainy forest" in rain["queries"][0]
    and "forest path" in rain["queries"][1]
    and "woodland rain" in rain["queries"][2],
    str(rain["queries"]),
)
check("no ayah words in queries", all("ayah" not in q and "quran" not in q for q in rain["queries"]))

print("== TikTok portrait recommendations ==")
tiktok = build_plan("nature", ["ocean"], ["calm_symbolic"])
from app.services.background_sets import _tiktok_vertical_query
vertical_queries = [_tiktok_vertical_query(q) for q in tiktok["queries"]]
check("vertical cue added", all(q.startswith("vertical ") for q in vertical_queries), str(vertical_queries))
check("wide landscape words removed", all("landscape" not in q and "wide" not in q for q in vertical_queries), str(vertical_queries))

print("== search again stays in the same categories ==")
a = pick_pack("nature", 0)
b = pick_pack("nature", 1)
check("rotate keeps mountain family", a["id"] == b["id"] == "mountains", f"{a['id']} / {b['id']}")
check("rotate still has 3 clips", len(b["clips"]) == 3)
check("rotate changes wording", [c[0] for c in a["clips"]] != [c[0] for c in b["clips"]])

print("== ranking uses style, categories, traits, coherence ==")
fog_mtn = {"id": "1", "provider": "pexels", "tags": "foggy mountains mist valley", "name": "fog", "orientation": "portrait", "width": 1080, "height": 1920, "duration": 20}
crowd = {"id": "2", "provider": "pexels", "tags": "crowd party concert people dancing", "name": "party", "orientation": "portrait", "width": 1080, "height": 1920, "duration": 20}
lake = {"id": "3", "provider": "pexels", "tags": "mountain lake calm water", "name": "lake", "orientation": "portrait", "width": 1080, "height": 1920, "duration": 20}
ranked = rank_set_hits(
    [crowd, lake],
    style="nature",
    query="calm mountain lake",
    orientation="portrait",
    need_dur=8.0,
    picked_blobs=["foggy mountains mist valley"],
    categories=["mountains", "fog"],
    traits=["clean_frame", "not_literal", "not_distracting"],
)
check("lake beats crowd after a mountain pick", ranked[0]["id"] == "3", str([x["id"] for x in ranked]))

bright = {"id": "4", "provider": "pexels", "tags": "bright sunny beach party crowd", "name": "beach", "orientation": "portrait", "width": 1080, "height": 1920, "duration": 20}
moody = {"id": "5", "provider": "pexels", "tags": "moody dark foggy mountains cinematic", "name": "mood", "orientation": "portrait", "width": 1080, "height": 1920, "duration": 20}
mood_rank = rank_set_hits(
    [bright, moody],
    style="nature",
    query="cinematic foggy mountains",
    orientation="portrait",
    need_dur=8.0,
    picked_blobs=[],
    categories=["mountains", "fog"],
    traits=["moody", "not_distracting", "clean_frame"],
)
check("moody trait prefers foggy mountains", mood_rank[0]["id"] == "5", str([x["id"] for x in mood_rank]))

print("== AI refine prompt never reads Quran ==")
check(
    "forbids ayah and tafsir analysis",
    "Do not mention Quran, ayahs, tafsir, translation, religion, or meaning" in STYLE_REFINE_PROMPT,
)
check("forbids scripture theme", "Do not invent a theme from scripture" in STYLE_REFINE_PROMPT)
check("uses style categories traits", "style, categories, and visual traits" in STYLE_REFINE_PROMPT)

print("== suggest is style-only and returns 3 clips ==")
import app.services.background_sets as setsvc

_real_pick = setsvc._pick_for_query
_calls: list[str] = []


def _fake_pick(query, style, orientation, need_dur, exclude, picked_blobs, categories=None, traits=None, strict_orientation=False):
    _calls.append(query)
    return {
        "provider": "pexels",
        "id": f"v{len(_calls)}",
        "kind": "video",
        "tags": query,
        "name": query,
        "duration": 24,
        "orientation": orientation,
    }


setsvc._pick_for_query = _fake_pick
try:
    reset_set_history()
    result = suggest_background_set("nature", "portrait", 33.0, [], None, None, 0, False, ["mountains", "fog"], list(setsvc.DEFAULT_TRAITS))
    check("three clips", len(result["clips"]) == 3, str(len(result["clips"])))
    check("equal duration share 11s", all(c["duration"] == 11.0 for c in result["clips"]), str([c["duration"] for c in result["clips"]]))
    check("no ayah fields", "ayah" not in result and all("ayah" not in c for c in result["clips"]))
    check("family mountains+fog", result["family"] == "mountains+fog", result["family"])
    check("source style without AI", result["source"] == "style")
    check("queries are mountain fog set", all("mountain" in q or "fog" in q or "mist" in q or "valley" in q for q in result["queries"]), str(result["queries"]))
    check("categories echoed", result["categories"] == ["mountains", "fog"])

    tiktok_result = suggest_background_set(
        "nature", "portrait", 33.0, [], None, None, 0, False,
        ["mountains", "fog"], ["calm_symbolic", *setsvc.DEFAULT_TRAITS], "tiktok",
    )
    check("TikTok result uses portrait query wording", all(q.startswith("vertical ") for q in tiktok_result["queries"]), str(tiktok_result["queries"]))
    check("TikTok result explains its framing", "TikTok-ready" in tiktok_result["note"])

    one = suggest_background_set(
        "nature", "portrait", 33.0, ["pexels:v1"], 1, "mountains+fog", 0, False, None, list(setsvc.DEFAULT_TRAITS),
    )
    check("replace returns one clip", len(one["clips"]) == 1 and one["clips"][0]["index"] == 1)
    check("replace recovers family from id", one["family"] == "mountains+fog")

    alias = suggest_background_set("dark_cinematic", "portrait", 30.0, use_ai=False)
    check("dark_cinematic becomes symbolic", alias["style"] == "symbolic", alias["style"])
    check("alias uses symbolic categories", "walking" in alias["categories"] or "silhouette" in alias["categories"], str(alias["categories"]))
finally:
    setsvc._pick_for_query = _real_pick

print("== refine drops Quran-ish queries ==")
import app.services.ai_client as aiclient
from app.services.ai_settings import has_ai_key as real_has

_orig_complete = aiclient.complete
_orig_has = setsvc.has_ai_key


def _fake_complete(system, user, json_object=True):
    check("refine user has no ayah text", "ayah" not in user.lower() and "surah" not in user.lower())
    check("refine user has categories", "CATEGORIES:" in user and "TRAITS:" in user)
    return '{"queries":["cinematic foggy mountains","peaceful mountain valley","quran recitation night sky"]}'


setsvc.has_ai_key = lambda: True
aiclient.complete = _fake_complete
try:
    out = refine_style_queries(
        "nature",
        ["a", "b", "c"],
        "Mountain set",
        ["mountains", "fog"],
        ["clean_frame"],
    )
    check("drops quran query so refine fails closed", out is None, str(out))
finally:
    setsvc.has_ai_key = _orig_has or real_has
    aiclient.complete = _orig_complete

if not all_pass:
    sys.exit(1)
print("OK")
