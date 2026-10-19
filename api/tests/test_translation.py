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
