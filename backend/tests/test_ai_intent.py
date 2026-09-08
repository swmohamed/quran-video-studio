"""AI Visual Intent: URL building, sanitizing, no-key fallback."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")

from app.services.ai_client import (
    build_endpoint,
    classify_http_error,
    normalize_base_url,
    resolve_protocol,
)
from app.services.ai_settings import (
    AiConfigError,
    mask_key,
    public_settings,
    redact,
    save_settings,
)
from app.services.ayah_ai_intent import (
    SYSTEM_PROMPT,
    IntentError,
    build_grounded_user_prompt,
    generate_ayah_intent,
    sanitize_intent,
)
from app.services.ayah_visuals import _pick_ranked, reset_visual_history, suggest_visuals
from app.services.tafsir import TafsirRecord

all_pass = True


def check(name: str, ok: bool, extra: str = "") -> None:
    global all_pass
    all_pass &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' -- ' + extra) if extra else ''}")


print("== endpoint URLs ==")
check(
    "openai base + responses",
    build_endpoint("https://api.openai.com", "openai_responses") == "https://api.openai.com/v1/responses",
    build_endpoint("https://api.openai.com", "openai_responses"),
)
check(
    "base already has /v1 + chat",
    build_endpoint("https://api.example.com/v1", "openai_chat")
    == "https://api.example.com/v1/chat/completions",
)
check(
    "no duplicated /v1/responses",
    build_endpoint("https://api.openai.com/v1/responses", "openai_responses")
    == "https://api.openai.com/v1/responses",
)
check(
    "trailing /v1 + responses",
    build_endpoint("https://api.openai.com/v1", "openai_responses")
    == "https://api.openai.com/v1/responses",
)
check(
    "anthropic messages",
    build_endpoint("https://api.anthropic.com", "anthropic_messages")
    == "https://api.anthropic.com/v1/messages",
)
check(
    "custom /v4 does not add /v1",
    build_endpoint("https://api.z.ai/api/coding/paas/v4", "openai_chat")
    == "https://api.z.ai/api/coding/paas/v4/chat/completions",
)
check(
    "custom /v4 already complete",
    build_endpoint("https://api.z.ai/api/coding/paas/v4/chat/completions", "openai_chat")
    == "https://api.z.ai/api/coding/paas/v4/chat/completions",
)
check("adds https", normalize_base_url("api.openai.com") == "https://api.openai.com")
try:
    normalize_base_url("http://")
    check("invalid url raises", False)
except AiConfigError as exc:
    check("invalid url raises", exc.code == "invalid_base_url", exc.code)

print("== auto protocol ==")
check("openai auto", resolve_protocol("openai", "auto") == "openai_responses")
check("anthropic auto", resolve_protocol("anthropic", "auto") == "anthropic_messages")
check("custom auto", resolve_protocol("custom", "auto") == "openai_chat")
check(
    "custom host openai still responses",
    resolve_protocol("custom", "auto", "https://api.openai.com") == "openai_responses",
)
try:
    resolve_protocol("openai", "soap")
    check("bad protocol raises", False)
except AiConfigError as exc:
    check("bad protocol raises", exc.code == "unsupported_protocol")

print("== error mapping ==")
check("401", classify_http_error(401, "Unauthorized").code == "invalid_key")
check("404 model", classify_http_error(404, "model not found").code == "model_not_found")
check("429", classify_http_error(429, "rate limit").code == "rate_limited")
check("bad url", classify_http_error(404, "no such host").code == "invalid_base_url")

print("== key masking ==")
check("openai mask", mask_key("sk-abc123secret") == "sk-••••••••••••")
check("anthropic mask", mask_key("sk-ant-secretvalue").startswith("sk-ant-"))
check("redact does not keep raw key", "sk-abc123secret" not in redact("header sk-abc123secret failed"))

print("== intent sanitizer ==")
rain = (
    "And Allah has sent down rain from the sky and given life thereby to "
    "the earth after its lifelessness."
)
clean = sanitize_intent(
    {
        "theme": "Rain bringing life to the earth",
        "mood": ["hopeful"],
        "subjects": ["rain", "plants"],
        "search_queries": [
            "rain falling on dry land",
            "green plants after rainfall",
            "night sky",
            "cinematic nature",
            "Allah on a throne",
        ],
        "avoid": ["night sky", "stars"],
    },
    rain,
)
check("keeps rain query", "rain falling on dry land" in clean.search_queries, str(clean.search_queries))
check("drops night sky on rain ayah", "night sky" not in [q.lower() for q in clean.search_queries], str(clean.search_queries))
check("drops cinematic nature", "cinematic nature" not in [q.lower() for q in clean.search_queries])
check("drops sacred depiction", all("allah" not in q.lower() for q in clean.search_queries), str(clean.search_queries))

night = sanitize_intent(
    {
        "theme": "Night",
        "mood": ["still"],
        "subjects": ["night"],
        "search_queries": ["night forest moonlight", "stars over desert night"],
        "avoid": [],
    },
    "And [by] the night when it passes",
)
check("night wording may keep night queries", any("night" in q for q in night.search_queries), str(night.search_queries))

grounded = sanitize_intent(
    {
        "theme_ar": "المطر يحيي الأرض",
        "theme_en": "Rain bringing the earth to life",
        "mood": ["hopeful"],
        "visual_subjects": ["rain", "dry earth", "green plants"],
        "search_queries": [
            "rain falling on dry cracked soil",
            "green shoots after rainfall",
            "clouds releasing rain over fields",
        ],
        "avoid": ["night sky", "stars"],
        "grounding_confidence": "high",
    },
    rain,
)
check("new theme_en", grounded.theme_en.startswith("Rain bringing"), grounded.theme_en)
check("new visual_subjects", "dry earth" in grounded.subjects, str(grounded.subjects))
check("new confidence", grounded.confidence == "high", grounded.confidence)
check("keeps 3 queries", len(grounded.search_queries) == 3, str(grounded.search_queries))

print("== duration pick prefers a long enough clip ==")
picked = _pick_ranked(
    [
        {"id": "short", "duration": 2.0},
        {"id": "fit", "duration": 5.6},
        {"id": "long", "duration": 40.0},
    ],
    5.4,
)
check("skips short clip", picked is not None and picked["id"] == "fit", str(picked))

print("== settings isolation + no-key fallback ==")
import app.services.ai_settings as aset

_orig_file = aset.SETTINGS_FILE
_orig_env = os.environ.pop("QVS_AI_API_KEY", None)
try:
    with tempfile.TemporaryDirectory() as tmp:
        aset.SETTINGS_FILE = Path(tmp) / "ai_settings.json"
        aset.SETTINGS_FILE.write_text(json.dumps({
            "enabled": False,
            "provider": "openai",
            "baseUrl": "https://api.openai.com",
            "protocol": "auto",
            "model": "",
            "apiKey": "",
        }), encoding="utf-8")
        reset_visual_history()
        try:
            suggest_visuals(89, 1, 2, "en-sahih", "portrait", 10.0, [], None, None, True)
            check("use_ai without key raises", False)
        except AiConfigError as exc:
            check("use_ai without key raises", exc.code == "no_key" and "API key" in str(exc), str(exc))

        aset.SETTINGS_FILE.write_text(json.dumps({
            "enabled": False,
            "provider": "openai",
            "baseUrl": "https://api.openai.com",
            "protocol": "auto",
            "model": "my-model",
            "apiKey": "sk-real-secret-key",
        }), encoding="utf-8")
        pub = public_settings()
        check("public hasKey", pub["hasKey"] is True)
        check("public hides raw key", "sk-real-secret-key" not in json.dumps(pub))
        save_settings({"apiKey": "sk-••••••••••••", "model": "other-model"})
        stored = json.loads(aset.SETTINGS_FILE.read_text(encoding="utf-8"))
        check("masked save keeps real key", stored["apiKey"] == "sk-real-secret-key")
        check("model updated", stored["model"] == "other-model")
finally:
    aset.SETTINGS_FILE = _orig_file
    if _orig_env is not None:
        os.environ["QVS_AI_API_KEY"] = _orig_env

print("== grounded prompt includes Arabic tafsir ==")
check("system is not a commentator", "NOT a Quran commentator" in SYSTEM_PROMPT)
check("system uses supplied tafsir", "supplied trusted Arabic Tafsir" in SYSTEM_PROMPT)
check("system forbids pretrained tafsir", "pretrained memory" in SYSTEM_PROMPT)
check("system asks for English queries", "search queries in English" in SYSTEM_PROMPT)

tafsir_65 = TafsirRecord(
    surah=16,
    ayah=65,
    source_id="ar.muyassar",
    source_name="Tafsir al-Muyassar",
    language="ar",
    text="والله أنزل من السحاب مطرًا، فأخرج به النبات من الأرض بعد أن كانت قاحلة يابسة",
    attribution="test",
)
prompt = build_grounded_user_prompt(
    surah=16,
    ayah=65,
    surah_name="An-Nahl",
    arabic="وَٱللَّهُ أَنزَلَ مِنَ ٱلسَّمَآءِ مَآءًۭ",
    translation=rain,
    tafsir=tafsir_65,
    nearby=["livestock"],
)
check("prompt has surah name", "An-Nahl" in prompt)
check("prompt has Arabic Quran", "وَٱللَّهُ أَنزَلَ" in prompt)
check("prompt has Arabic tafsir", "قاحلة يابسة" in prompt)
check("prompt names tafsir source", "Tafsir al-Muyassar" in prompt)
check("prompt does not English-render tafsir", "He sent down rain from the clouds" not in prompt)
check("prompt keeps English translation separately", "sent down rain from the sky" in prompt)
missing = build_grounded_user_prompt(
    surah=112, ayah=1, surah_name="Al-Ikhlas", arabic="قُلْ هُوَ ٱللَّهُ أَحَدٌ",
    translation="Say, He is Allah, [who is] One", tafsir=None,
)
check("missing tafsir is marked", "not available" in missing and "do not invent" in missing)

print("== invalid JSON retries then fails ==")
import app.services.ayah_ai_intent as intent_mod

_real_complete = intent_mod.complete
_calls = {"n": 0}


def _bad_then_good(system, user, *, json_object=True):
    _calls["n"] += 1
    if _calls["n"] == 1:
        return "this is not json"
    return json.dumps({
        "theme_ar": "المطر",
        "theme_en": "Rain on dry land",
        "mood": ["hopeful"],
        "visual_subjects": ["rain"],
        "search_queries": ["rain falling on dry land", "green plants after rain"],
        "avoid": ["night sky"],
        "grounding_confidence": "high",
    })


intent_mod.complete = _bad_then_good
try:
    recovered = generate_ayah_intent(
        rain, surah=16, ayah=65, arabic="ماء", tafsir=tafsir_65,
    )
    check("retries after invalid JSON", _calls["n"] == 2, str(_calls["n"]))
    check("recovered rain query", "rain" in recovered.search_queries[0], recovered.search_queries[0])
    check("stores tafsir source", recovered.tafsir_source == "ar.muyassar", recovered.tafsir_source)
finally:
    intent_mod.complete = _real_complete


def _always_bad(system, user, *, json_object=True):
    return "still not json"


intent_mod.complete = _always_bad
try:
    generate_ayah_intent(rain, surah=16, ayah=65, tafsir=tafsir_65)
    check("invalid JSON eventually raises", False)
except IntentError:
    check("invalid JSON eventually raises", True)
except Exception as exc:
    check("invalid JSON eventually raises", False, type(exc).__name__)
finally:
    intent_mod.complete = _real_complete


def _low_conf(system, user, *, json_object=True):
    return json.dumps({
        "theme_en": "unclear",
        "mood": [],
        "visual_subjects": ["landscape"],
        "search_queries": ["open grassland landscape"],
        "avoid": [],
        "grounding_confidence": "low",
    })


intent_mod.complete = _low_conf
try:
    generate_ayah_intent(rain, surah=16, ayah=65, tafsir=tafsir_65)
    check("low confidence raises", False)
except IntentError as exc:
    check("low confidence raises", "low grounding" in str(exc), str(exc))
finally:
    intent_mod.complete = _real_complete

print("== mocked AI path is per ayah ==")
import app.services.ayah_visuals as visualsvc
import app.services.tafsir as tafsirsvc

_real_gen = intent_mod.generate_ayah_intent
_real_fill = visualsvc._fill_concept
_real_fill_q = visualsvc._fill_intent_queries
_real_has = aset.has_ai_key
_real_tafsir = tafsirsvc.get_tafsir
_gen_calls: list[dict] = []


def _fake_tafsir(surah, ayah):
    text = (
        "والله أنزل من السحاب مطرًا"
        if ayah == 65 else
        "وإن لكم في الأنعام لعبرة، نسقيكم مما في بطونها من لبن"
    )
    return TafsirRecord(
        surah=surah, ayah=ayah, source_id="ar.muyassar",
        source_name="Tafsir al-Muyassar", language="ar",
        text=text, attribution="test",
    )


def _fake_gen(translation, *, surah, ayah, nearby=None, arabic="", surah_name="", tafsir=None):
    _gen_calls.append({
        "ayah": ayah,
        "arabic": arabic,
        "surah_name": surah_name,
        "tafsir_text": getattr(tafsir, "text", ""),
        "translation": translation,
        "nearby": list(nearby or []),
    })
    return sanitize_intent(
        {
            "theme_en": f"ayah {ayah}",
            "theme_ar": "موضوع",
            "mood": ["calm"],
            "visual_subjects": ["rain"] if ayah == 65 else ["livestock"],
            "search_queries": [f"unique clip for ayah {ayah}"],
            "avoid": ["night sky"],
            "grounding_confidence": "high",
        },
        translation,
        arabic,
        getattr(tafsir, "text", ""),
    )


def _fake_fill_q(queries, concept, orientation, audio_duration, exclude, picked_blobs, used_queries, avoid=None):
    return {
        "provider": "pexels",
        "id": f"ai-{concept.query}",
        "kind": "video",
        "tags": concept.query,
        "name": concept.query,
        "duration": audio_duration,
        "matchQuery": concept.query,
        "matchTheme": concept.theme,
        "matchReason": concept.reason,
    }

aset.has_ai_key = lambda: True
intent_mod.generate_ayah_intent = _fake_gen
tafsirsvc.get_tafsir = _fake_tafsir
visualsvc._fill_intent_queries = _fake_fill_q
visualsvc._fill_concept = lambda *a, **k: None
try:
    reset_visual_history()
    result = suggest_visuals(
        16, 65, 66, "en-sahih", "portrait", 12.0,
        [],
        [{"ayah": 65, "duration": 5.4}, {"ayah": 66, "duration": 6.2}],
        None,
        True,
    )
    slots = result["slots"]
    check("two AI slots", len(slots) == 2, str(len(slots)))
    check("ayah order", [s["ayah"] for s in slots] == [65, 66], str([s["ayah"] for s in slots]))
    check("65 duration 5.4", slots[0]["duration"] == 5.4)
    check("66 duration 6.2", slots[1]["duration"] == 6.2)
    check("queries differ", slots[0]["query"] != slots[1]["query"], f"{slots[0]['query']} / {slots[1]['query']}")
    check("not first-ayah clone", "65" in slots[0]["query"] and "66" in slots[1]["query"], str([s["query"] for s in slots]))
    check("source ai", all(s.get("source") == "ai" for s in slots))
    check("intent stored", bool(slots[0].get("intent") and slots[1].get("intent")))
    check("two independent GLM calls", len(_gen_calls) == 2, str(len(_gen_calls)))
    check("Arabic Quran passed", all(c["arabic"] for c in _gen_calls), str([bool(c["arabic"]) for c in _gen_calls]))
    check("Arabic tafsir passed independently", _gen_calls[0]["tafsir_text"] != _gen_calls[1]["tafsir_text"] and "مطر" in _gen_calls[0]["tafsir_text"] and "أنعام" in _gen_calls[1]["tafsir_text"])
    check("surah name passed", all("Nahl" in c["surah_name"] for c in _gen_calls), str([c["surah_name"] for c in _gen_calls]))
    check("debug has tafsir source", slots[0]["debug"]["tafsirSource"] == "Tafsir al-Muyassar")
    check("debug selected video", slots[0]["debug"]["selectedVideo"] == "pexels:ai-unique clip for ayah 65")
    check("debug no fallback", slots[0]["debug"]["fallback"] is None)
finally:
    intent_mod.generate_ayah_intent = _real_gen
    visualsvc._fill_intent_queries = _real_fill_q
    visualsvc._fill_concept = _real_fill
    tafsirsvc.get_tafsir = _real_tafsir
    aset.has_ai_key = _real_has

print("== AI failure falls back to lexicon ==")


def _fail_gen(*_a, **_k):
    raise IntentError("low grounding confidence")


def _lex_fill(concept, orientation, audio_duration, exclude, picked_blobs, used_queries):
    return {
        "provider": "pixabay",
        "id": f"lex-{concept.query}",
        "kind": "video",
        "tags": concept.query,
        "name": concept.query,
        "duration": audio_duration or 6,
        "matchQuery": concept.query,
        "matchTheme": concept.theme,
        "matchReason": concept.reason,
    }

aset.has_ai_key = lambda: True
intent_mod.generate_ayah_intent = _fail_gen
tafsirsvc.get_tafsir = _fake_tafsir
visualsvc._fill_intent_queries = lambda *a, **k: None
visualsvc._fill_concept = _lex_fill
try:
    reset_visual_history()
    fallback = suggest_visuals(
        16, 65, 65, "en-sahih", "portrait", 5.6,
        [], [{"ayah": 65, "duration": 5.6}], None, True,
    )
    slot = fallback["slots"][0]
    check("fallback still returns a slot", slot["ayah"] == 65)
    check("fallback source lexicon", slot["source"] == "lexicon", str(slot.get("source")))
    check("fallback keeps duration", slot["duration"] == 5.6)
    check("fallback has a clip", slot["item"] is not None)
    check("fallback flagged in debug", slot["debug"]["fallback"] == "lexicon")
    check("fallback still recorded tafsir source", slot["debug"]["tafsirSource"] == "Tafsir al-Muyassar")
    check("fallback does not block", "smart match" in fallback["note"].lower() or slot["item"] is not None)
except Exception as exc:
    check("fallback still returns a slot", False, type(exc).__name__ + ": " + str(exc))
finally:
    intent_mod.generate_ayah_intent = _real_gen
    visualsvc._fill_intent_queries = _real_fill_q
    visualsvc._fill_concept = _real_fill
    tafsirsvc.get_tafsir = _real_tafsir
    aset.has_ai_key = _real_has

if not all_pass:
    sys.exit(1)
print("OK")
