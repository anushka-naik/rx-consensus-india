from api.blocks import BLOCKS, PHOTO_SOURCES
from pipeline.photo_readers import PHOTO_READERS


def test_every_photo_reader_gets_extract_and_translate_blocks():
    for reader in PHOTO_READERS:
        extract = BLOCKS[f"extract_{reader.key}_image"]
        translate = BLOCKS[f"translate_{reader.key}_image"]
        assert extract.depends_on == ("condition",)
        assert translate.depends_on == (extract.id,)
        assert extract.short_label == reader.label
    assert len(PHOTO_SOURCES) == len(PHOTO_READERS)


def test_configured_qwen_reader_preserves_template_and_plain_mode(monkeypatch):
    from dataclasses import replace
    from api import blocks

    calls = []
    reader = blocks.PHOTO_READER_FOR['extract_qwen_image']
    fake = replace(reader,
                   read=lambda image, *, template: calls.append(template) or {'name': 'Test'},
                   transcribe=lambda image: {'text': 'Original text', 'structured': False})
    monkeypatch.setitem(blocks.PHOTO_READER_FOR, 'extract_qwen_image', fake)
    template = {'name': None}
    structured = blocks.configured_blocks(True, template)
    plain = blocks.configured_blocks(False, template)
    assert structured['extract_qwen_image'].run({'conditioned': None}) == {'fields': {'name': 'Test'}}
    assert plain['extract_qwen_image'].run({'conditioned': None}) == {'text': 'Original text', 'structured': False}
    assert calls == [template]


def test_qwen_translation_routes_to_sarvam_and_preserves_original(monkeypatch):
    from api import blocks

    monkeypatch.setattr(blocks, 'apply_lexicon', lambda fields: (fields, []))
    monkeypatch.setattr(blocks, 'translate_fields_sarvam', lambda fields: {'fields': {'name': 'Test'}, 'translated': True})
    monkeypatch.setattr(blocks, 'translate_fields', lambda *a, **kw: (_ for _ in ()).throw(AssertionError('Wrong translator')))
    fields = {'name': 'परीक्षण'}
    output = blocks.configured_blocks(True, {'name': None})['translate_qwen_image'].run({'fields': fields})
    assert output['fields'] == {'name': 'Test'}
    assert output['original_fields'] == fields


def test_sarvam_missing_optional_dependency_fails_only_its_branch(monkeypatch):
    import sys
    from pipeline import translation_sarvam

    monkeypatch.setitem(sys.modules, 'transformers', None)
    monkeypatch.setattr(translation_sarvam, '_model', None)
    assert translation_sarvam.translate_fields_sarvam({'name': 'Test'}) == {'fields': {'name': 'Test'}, 'translated': False}
    result = translation_sarvam.translate_fields_sarvam({'name': 'परीक्षण'})
    assert result['fields'] == {'name': 'परीक्षण'}
    assert not result['translated']
    assert 'optional transformers package' in result['translation_error']
