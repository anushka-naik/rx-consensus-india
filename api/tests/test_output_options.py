"""Run-specific output modes, schema validation, and cache isolation."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import cache, main
from api.blocks import BLOCKS, configured_blocks
from api.cache import BlockCache
from pipeline import extraction_medgemma as extraction
from pipeline import translation_medgemma as translation
from pipeline import ollama_client
from pipeline.agreement import compare_template_extractions
from pipeline.output_templates import DEFAULT_TEMPLATE, output_cache_key, template_schema, validation_error


class Response:
    def __init__(self, content):
        self.content = content

    def iter_lines(self):
        yield json.dumps({"message": {"content": self.content}, "done": True, "done_reason": "stop"}).encode()

    def close(self):
        pass

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": self.content}}


def events(client, run_id):
    response = client.get(f"/api/pipeline/run/{run_id}/events")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "DEFAULT_CACHE_DIR", tmp_path / "cache")
    with TestClient(main.app) as client:
        yield client


def test_template_schema_preserves_types_and_requires_shape():
    schema = template_schema({"name": None, "pulse": 0, "seen": False, "drugs": [{"name": None}]})
    assert validation_error({"name": "Test", "pulse": 78, "seen": None, "drugs": []}, schema) is None
    assert validation_error({"name": "Test", "pulse": "78", "seen": None, "drugs": []}, schema)
    assert validation_error({"name": "Test", "pulse": None, "seen": False, "drugs": [], "invented": True}, schema)


@pytest.mark.parametrize("template", [[], {}, {"drugs": []}, {"drugs": [None, None]}, {"error": None}])
def test_invalid_templates_are_rejected(template):
    with pytest.raises(ValueError):
        template_schema(template)


def test_text_extraction_sends_schema_and_rejects_wrong_output(monkeypatch):
    calls = []
    template = {"patient_name": None}

    def post(url, json, timeout, **kwargs):
        calls.append(json)
        return Response('{"unexpected": "made up"}')

    monkeypatch.setattr(ollama_client.requests, "post", post)
    out = extraction.extract_fields("Test Patient", template=template)
    assert calls[0]["format"] == template_schema(template)
    assert '"patient_name"' in calls[0]["messages"][0]["content"]
    assert "template" in out["error"]
    assert out["raw"] == '{"unexpected": "made up"}'


def test_plain_text_has_no_json_constraint(monkeypatch):
    calls = []
    monkeypatch.setattr(ollama_client.requests, "post", lambda url, json, timeout, **kwargs: (calls.append(json), Response("Test Patient\nAge: 34"))[1])
    result = extraction.read_plain_text(text="Test Patient Age 34")
    assert result == {"text": "Test Patient\nAge: 34", "structured": False}
    assert "format" not in calls[0]


def test_custom_translation_uses_custom_keys(monkeypatch):
    monkeypatch.setattr(ollama_client.requests, "post", lambda *a, **kw: Response('{"patient_name": "Ramesh"}'))
    result = translation.translate_fields({"patient_name": "रमेश"}, template={"patient_name": None})
    assert result["translated"] is True
    assert result["fields"] == {"patient_name": "Ramesh"}


def test_custom_agreement_compares_nested_new_fields():
    result = compare_template_extractions({
        "a": {"prescriber": {"name": "Test Doctor"}, "meds": [{"duration": "5d"}]},
        "b": {"prescriber": {"name": "Test Doctor"}, "meds": [{"duration": "7d"}]},
    })
    rows = {r["field"]: r for r in result["rows"]}
    assert rows["prescriber.name"]["level"] == "agree"
    assert rows["meds[0].duration"]["level"] == "conflict"


def test_cache_variants_isolate_extractions_but_reuse_ocr(tmp_path):
    a = BlockCache(tmp_path, "image", variant=output_cache_key(True, {"name": None}))
    b = BlockCache(tmp_path, "image", variant=output_cache_key(True, {"age": None}))
    plain = BlockCache(tmp_path, "image", variant=output_cache_key(False, None))
    a.save("ocr_doctr", {"text": "same page"})
    a.save("extract_medgemma_image", {"fields": {"name": "Test"}})
    assert b.load("ocr_doctr") == {"text": "same page"}
    assert b.load("extract_medgemma_image") is None
    assert plain.load("extract_medgemma_image") is None
    assert a.cached_blocks() == ["extract_medgemma_image", "ocr_doctr"]
    assert b.cached_blocks() == ["ocr_doctr"]


def test_api_output_modes_and_template_changes_do_not_replay_old_fields(client, monkeypatch):
    calls = []

    def post(url, json, timeout, **kwargs):
        calls.append(json)
        if "format" not in json:
            return Response("Test Patient Age 34")
        key = next(iter(json["format"]["properties"]))
        return Response(__import__('json').dumps({key: "Test value"}))

    monkeypatch.setattr(ollama_client.requests, "post", post)
    image = Path(__file__).resolve().parents[2] / "samples/placeholder_smoke_test.png"
    enabled = ["condition", "extract_medgemma_image", "translate_medgemma_image", "agreement"]

    def run(structured, template):
        response = client.post('/api/pipeline/run', files={"image": ("test.png", image.read_bytes(), "image/png")}, data={
            "enabled_blocks": json.dumps(enabled), "structured_output": str(structured).lower(),
            "output_template": json.dumps(template),
        })
        assert response.status_code == 202, response.text
        output = events(client, response.json()["run_id"])
        assert output[-1] == {"status": "complete"}
        return {e["block_id"]: e for e in output if "block_id" in e}

    first = run(True, {"patient_name": None})
    second = run(True, {"summary": None})
    replay = run(True, {"patient_name": None})
    plain = run(False, {"malformed": []})  # retained/invalid templates are ignored when off
    assert first["extract_medgemma_image"]["output"]["fields"] == {"patient_name": "Test value"}
    assert second["extract_medgemma_image"]["output"]["fields"] == {"summary": "Test value"}
    assert second["extract_medgemma_image"]["cached"] is False
    assert second["condition"]["cached"] is True
    assert replay["extract_medgemma_image"]["cached"] is True
    assert plain["extract_medgemma_image"]["output"]["text"] == "Test Patient Age 34"
    assert "translate_medgemma_image" not in plain and "agreement" not in plain
    assert len(calls) == 3


def test_api_exposes_presets_and_rejects_bad_template_before_inference(client):
    options = client.get('/api/output-options').json()
    assert options['default_template'] == DEFAULT_TEMPLATE
    assert {p['id'] for p in options['presets']} == {'clinical', 'medications', 'vitals'}
    response = client.post('/api/pipeline/run', files={"image": ("test.png", b"unused", "image/png")}, data={
        "enabled_blocks": '["condition"]', "output_template": '{"meds": []}',
    })
    assert response.status_code == 400
    assert 'example item' in response.json()['detail']


def test_configured_blocks_keep_global_registry_and_other_runs_isolated(monkeypatch):
    monkeypatch.setattr('api.blocks.extract_fields', lambda text, *, template: {"template_keys": list(template)})
    original = BLOCKS['extract_medgemma_text_doctr'].run
    a = configured_blocks(True, {"name": None})
    b = configured_blocks(True, {"age": None})
    assert a['extract_medgemma_text_doctr'].run({"text": "same input"})['fields']['template_keys'] == ['name']
    assert b['extract_medgemma_text_doctr'].run({"text": "same input"})['fields']['template_keys'] == ['age']
    assert BLOCKS['extract_medgemma_text_doctr'].run is original


def test_api_loop_failure_keeps_ocr_and_does_not_cache_partial_reading(client, monkeypatch, tmp_path):
    from dataclasses import replace

    class Aborted(Response):
        def iter_lines(self):
            yield json.dumps({'message': {'content': 'Unverified partial'}, 'done': False}).encode()
            yield json.dumps({'error': 'prediction aborted, token repeat limit reached'}).encode()

    monkeypatch.setattr(ollama_client.requests, 'post', lambda *a, **kw: Aborted(''))
    monkeypatch.setitem(BLOCKS, 'ocr_doctr', replace(BLOCKS['ocr_doctr'], run=lambda _: {'text': 'Known OCR output'}))
    image = Path(__file__).resolve().parents[2] / 'samples/placeholder_smoke_test.png'
    response = client.post('/api/pipeline/run', files={'image': ('test.png', image.read_bytes(), 'image/png')}, data={
        'enabled_blocks': '["condition","ocr_doctr","extract_medgemma_image"]',
        'structured_output': 'false',
    })
    assert response.status_code == 202
    result = events(client, response.json()['run_id'])
    final = {e['block_id']: e for e in result if 'block_id' in e}
    assert final['ocr_doctr']['output']['text'] == 'Known OCR output'
    error = final['extract_medgemma_image']
    assert error['error_code'] == 'model_repetition'
    assert error['partial_output'] == 'Unverified partial'
    assert len(error['inference']) == 2
    assert 'output' not in error
    assert not list((tmp_path / 'cache').glob('**/extract_medgemma_image.pkl'))
    assert result[-1] == {'status': 'complete'}


def test_extraction_prompts_carry_the_clinical_reading_rules():
    from pipeline.extraction_medgemma import CLINICAL_READING_RULES, _output_prompt, photo_output_prompt
    for prompt in (_output_prompt(None, False), _output_prompt(None, True),
                   _output_prompt(DEFAULT_TEMPLATE, True), photo_output_prompt(DEFAULT_TEMPLATE)):
        assert CLINICAL_READING_RULES in prompt
    assert "doctor" in CLINICAL_READING_RULES and "mcg is not mg" in CLINICAL_READING_RULES


def test_ocr_results_are_shared_across_output_templates(tmp_path):
    a = BlockCache(tmp_path, "image", variant=output_cache_key(True, {"name": None}))
    b = BlockCache(tmp_path, "image", variant=output_cache_key(True, {"age": None}))
    for block in ("condition", "ocr_doctr", "ocr_paddle_devanagari", "ocr_surya_devanagari"):
        a.save(block, {"text": "x"})
        assert b.load(block) == {"text": "x"}
    a.save("extract_medgemma_image", {"fields": {}})
    assert b.load("extract_medgemma_image") is None
