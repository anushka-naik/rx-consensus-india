"""Translation layer -- normalizes MedGemma-extracted fields to English
(Latin script) via the same local MedGemma model, so extractions that
came out in Hindi/Devanagari can be compared against English ones in
the agreement step.

Proper names are transliterated rather than translated; drug names,
numbers, units and sig abbreviations are left alone. Extractions with
no non-Latin text skip the model call entirely.

On a failed or malformed translation, the original fields are returned
unchanged alongside a `translation_error`, so one bad translation
downgrades that source to "untranslated" instead of dropping it from
the comparison.

Requires the same Ollama setup as extraction_medgemma.py.
"""

from __future__ import annotations

import json
import re
import unicodedata


from pipeline.clinical_glossary import map_strings, normalize_clinical_terms
from pipeline.ollama_client import DEFAULT_TIMEOUT, MODEL, chat
from pipeline.output_templates import template_schema, validation_error

SCHEMA_KEYS = {"patient", "conditions", "medications", "vitals", "allergies"}

TRANSLATE_PROMPT = """You are given JSON fields extracted from a \
handwritten Indian clinical prescription. Some string values may be in \
Hindi or another Indian language/script. Return the same JSON object with \
exactly the same structure, keys and list items, where every string value \
is in English, written in Latin script:

- Translate instructions and descriptions into English, e.g. \
"1 गोली दिन में 3 बार" -> "1 tablet 3 times a day", "5 दिन" -> "5 days".
- Transliterate personal names into Latin letters instead of translating \
them, e.g. "रमेश कुमार" -> "Ramesh Kumar".
- Keep drug names, numbers, units and abbreviations (OD, BD, TDS, HS, PRN, \
mg, ml) exactly as they are. Never translate a drug name into a common word \
(e.g. not "Injection" for a medicine name): if a drug name is in Hindi, write \
its standard generic spelling in Latin letters.
- Write dosage forms as "tablet", "capsule" or "drop", never "bullet".
- Keep a diagnosis as one short English term (e.g. "Hypertension", "Type 2 Diabetes").
- Leave values that are already in English unchanged.
- If a value is unreadable or meaningless, leave it unchanged -- do not guess.
- Do not add, remove, merge, reorder or correct any field or list item.

Respond with only the JSON object, no other prose."""


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _is_non_latin_letter(ch: str) -> bool:
    if unicodedata.category(ch)[0] not in "LM":
        return False
    return "LATIN" not in unicodedata.name(ch, "")


def needs_translation(fields: dict) -> bool:
    return any(_is_non_latin_letter(ch) for s in _strings(fields) for ch in s)


_DEVANAGARI = "\u0900-\u0963\u0971-\u097f"  # letters and signs, not digits or danda
_GARBLED = [
    re.compile(r"[\^|~_\\@#$*<>={}\[\]€%]"),             # symbols no prescription value contains
    re.compile(rf"[0-9][{_DEVANAGARI}]"),                # an ASCII digit running into a letter ("7ै", "4ँ")
    re.compile(rf"(?:^|[\s\d])[\u093e-\u094d\u0901-\u0903]"),  # a vowel sign with no letter to sit on
    re.compile(rf"[{_DEVANAGARI}][^\s{_DEVANAGARI}\u0964-\u096f0-9.,;:()/+°-]"),  # glued to other symbols
]


def looks_garbled(text: str) -> bool:
    """True for OCR noise such as "7ै5ू" or "लटऐ फ़^": text no translator can
    honestly translate. Asked anyway, MedGemma has turned such strings into
    real drug names (Loratadine, Atorvastatin) that appear nowhere on the page."""
    return any(_is_non_latin_letter(ch) for ch in text) and any(p.search(text) for p in _GARBLED)


def _keep_garbled(original, translated):
    """Restores garbled originals in place of whatever the model made of them.
    Structures are walked in parallel; they match after schema validation."""
    if isinstance(original, str):
        return original if looks_garbled(original) else translated
    if isinstance(original, dict) and isinstance(translated, dict):
        return {k: _keep_garbled(original.get(k), v) for k, v in translated.items()}
    if isinstance(original, list) and isinstance(translated, list) and len(original) == len(translated):
        return [_keep_garbled(o, t) for o, t in zip(original, translated)]
    return translated


def translate_fields(fields: dict, timeout: float = DEFAULT_TIMEOUT, *, template: dict | None = None) -> dict:
    """Returns {"fields": <English fields>, "translated": bool}, plus
    "translation_error" (with the original fields) if translation failed."""
    if not needs_translation(fields):
        return {"fields": fields, "translated": False}

    glossed = map_strings(fields, normalize_clinical_terms)
    response = chat(
        {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": TRANSLATE_PROMPT},
                {"role": "user", "content": json.dumps(glossed, ensure_ascii=False)},
            ],
            "format": template_schema(template) if template is not None else "json",
            "stream": False,
        },
        timeout=timeout,
    )
    raw = response["message"]["content"]
    try:
        translated = json.loads(raw)
    except json.JSONDecodeError:
        return {"fields": fields, "translated": False,
                "translation_error": "model did not return valid JSON", "raw": raw}
    if (not isinstance(translated, dict)
        or (template is None and not SCHEMA_KEYS <= set(translated))
        or (template is not None and validation_error(translated, template_schema(template)))):
        return {"fields": fields, "translated": False,
                "translation_error": "model output did not match the extraction schema",
                "raw": raw}
    # Models leave common sig phrases untranslated ("1 बार", "भोजन के बाद"):
    # one more deterministic pass catches them.
    return {"fields": map_strings(_keep_garbled(fields, translated), normalize_clinical_terms), "translated": True}
