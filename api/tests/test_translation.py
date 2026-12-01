"""Tests for the MedGemma translation layer's plumbing -- the Ollama
call is mocked, so these check pass-through, parsing and failure
handling, not translation quality."""

import json

import pytest

from pipeline import translation_medgemma as tm
from pipeline import ollama_client

LATIN = {
    "patient": {"name": "Ramesh Kumar", "age": "45"},
    "conditions": ["Asthma"],
    "medications": [{"name": "Paracetamol", "dose": "650 mg", "frequency": "TDS"}],
    "vitals": {"bp": None, "pulse": None, "other": []},
    "allergies": [],
}
HINDI = {**LATIN, "patient": {"name": "रमेश कुमार", "age": "45 वर्ष"}}


class _FakeResponse:
    def __init__(self, content: str):
        self._content = content

    def iter_lines(self):
        yield json.dumps({"message": {"content": self._content}, "done": True, "done_reason": "stop"}).encode()

    def close(self):
        pass

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": self._content}}


@pytest.fixture
def fake_ollama(monkeypatch):
    calls = []

    def install(content: str):
        def fake_post(url, json, timeout, **kwargs):  # noqa: A002 -- mirrors requests.post
            calls.append(json)
            return _FakeResponse(content)

        monkeypatch.setattr(ollama_client.requests, "post", fake_post)
        return calls

    return install


def test_needs_translation_detects_non_latin_script():
    assert not tm.needs_translation(LATIN)
    assert tm.needs_translation(HINDI)
    assert not tm.needs_translation({"patient": {"name": "José Müller"}})


def test_latin_fields_pass_through_without_model_call(fake_ollama):
    calls = fake_ollama("{}")
    assert tm.translate_fields(LATIN) == {"fields": LATIN, "translated": False}
    assert calls == []


def test_non_latin_fields_are_sent_and_parsed(fake_ollama):
    translated = {**LATIN, "patient": {"name": "Ramesh Kumar", "age": "45 years"}}
    calls = fake_ollama(json.dumps(translated))

    result = tm.translate_fields(HINDI)

    assert result == {"fields": translated, "translated": True}
    assert "रमेश कुमार" in calls[0]["messages"][1]["content"]


def test_invalid_model_output_falls_back_to_original_with_error(fake_ollama):
    fake_ollama("not json at all")
    result = tm.translate_fields(HINDI)
    assert result["fields"] == HINDI
    assert result["translated"] is False
    assert "valid JSON" in result["translation_error"]


def test_model_output_missing_schema_keys_falls_back(fake_ollama):
    fake_ollama(json.dumps({"translation": "Ramesh Kumar"}))
    result = tm.translate_fields(HINDI)
    assert result["fields"] == HINDI
    assert "schema" in result["translation_error"]


def test_sarvam_uses_the_english_gloss_written_on_the_page(monkeypatch):
    from pipeline import translation_sarvam as ts
    calls = []
    monkeypatch.setattr(ts, "translate_text", lambda text, **_: calls.append(text) or "MODEL")
    out = ts.translate_fields_sarvam({"conditions": ["हाइपोथायरॉइडिज़्म (Hypothyroidism)", "टाइप 2 मधुमेह"]})
    assert out["fields"]["conditions"][0] == "Hypothyroidism"
    assert calls == ["टाइप 2 मधुमेह"]  # only the string without a gloss reaches the model


def test_sarvam_explanations_are_trimmed_from_short_values():
    from pipeline.translation_sarvam import _trim
    assert _trim("ऑस्टियोआर्थराइटिस", "Osteoarthritis is a condition that causes pain and stiffness in the joints.") == "Osteoarthritis"
    assert _trim("हाइपोथायरॉइडिज़्म", "Hypothyroidism is a condition where the thyroid gland produces too little.") == "Hypothyroidism"
    assert _trim("सुबह खाली पेट", "In the morning on an empty stomach") == "In the morning on an empty stomach"
    assert _trim("कविता मिश्रा", "Kavita Mishra") == "Kavita Mishra"


GARBLED = ["7ै5ू", "लटऐ फ़^", "ट4ँट14 + लटकफ़^ )3", "टथटकफ़म|"]
READABLE = ["मेटफॉर्मिन 500 मि.ग्रा.", "कविता मिश्रा", "55 वर्ष", "५५ वर्ष", "दिन में 2 बार (खाने के बाद)",
            "थायरोक्सिन 50 mcg", "सल्फा दवाओं से एलर्जी", "१२८/५, स्वरूप नगर", "कैल्शियम + विटामिन डी3",
            "टाइप 2 मधुमेह", "हाइपोथायरॉइडिज़्म (Hypothyroidism)", "1 गोली", "डॉ. नेहा गुप्ता", "तापमान: 98.4°F"]


def test_garbled_ocr_is_recognized_and_readable_text_is_not():
    from pipeline.translation_medgemma import looks_garbled
    assert all(looks_garbled(t) for t in GARBLED)
    assert not [t for t in READABLE if looks_garbled(t)]


def test_translation_cannot_turn_ocr_noise_into_a_drug(monkeypatch):
    """Seen live: MedGemma translated "लटऐ फ़^" to "Loratadine"."""
    import json as _json
    from pipeline import translation_medgemma as tm
    original = {"patient": {"name": "कविता मिश्रा", "age": None}, "conditions": [],
                "medications": [{"name": "लटऐ फ़^", "dose": None, "frequency": "1 गोली"}],
                "vitals": {"bp": None, "pulse": None, "other": []}, "allergies": []}
    model_output = {"patient": {"name": "Kavita Mishra", "age": None}, "conditions": [],
                    "medications": [{"name": "Loratadine", "dose": None, "frequency": "1 tablet"}],
                    "vitals": {"bp": None, "pulse": None, "other": []}, "allergies": []}
    monkeypatch.setattr(tm, "chat", lambda *a, **k: {"message": {"content": _json.dumps(model_output)}})
    out = tm.translate_fields(original)
    assert out["fields"]["medications"][0]["name"] == "लटऐ फ़^"
    assert out["fields"]["medications"][0]["frequency"] == "1 tablet"
    assert out["fields"]["patient"]["name"] == "Kavita Mishra"


def test_glossary_handles_numerals_units_and_sig_phrases():
    from pipeline.clinical_glossary import normalize_clinical_terms as n
    assert n("१४०/९० मि.मी. पारा") == "140/90 mmHg"
    assert n("९८.४° फारेनहाइट") == "98.4° F"
    assert n("६८ किग्रा.") == "68 kg"
    assert n("सप्ताह में 1 बार") == "once a week"
    assert n("आवश्यकतानुसार") == "as needed"
    assert n("1 tablet भोजन के बाद") == "1 tablet after meals"


def test_medgemma_translation_cleans_leftover_hindi(monkeypatch):
    import json as _json
    from pipeline import translation_medgemma as tm
    original = {"patient": {"name": "कविता", "age": None}, "conditions": [],
                "medications": [{"name": "Metformin", "dose": None, "frequency": "सुबह-शाम"}],
                "vitals": {"bp": None, "pulse": None, "other": []}, "allergies": []}
    leftover = {"patient": {"name": "Kavita", "age": None}, "conditions": [],
                "medications": [{"name": "Metformin", "dose": None, "frequency": "morning 1 बार भोजन के बाद"}],
                "vitals": {"bp": None, "pulse": None, "other": []}, "allergies": []}
    monkeypatch.setattr(tm, "chat", lambda *a, **k: {"message": {"content": _json.dumps(leftover)}})
    assert tm.translate_fields(original)["fields"]["medications"][0]["frequency"] == "morning 1 times after meals"
