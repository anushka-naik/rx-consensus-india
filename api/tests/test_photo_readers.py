from api.blocks import BLOCKS, PHOTO_SOURCES
from pipeline.extraction_internvl import _conform_to_template
from pipeline.output_templates import DEFAULT_TEMPLATE
from pipeline.photo_readers import PHOTO_READERS


def test_every_photo_reader_gets_extract_and_translate_blocks():
    for reader in PHOTO_READERS:
        extract = BLOCKS[f"extract_{reader.key}_image"]
        translate = BLOCKS[f"translate_{reader.key}_image"]
        assert extract.depends_on == ("condition",)
        assert translate.depends_on == (extract.id,)
        assert extract.short_label == reader.label
    assert len(PHOTO_SOURCES) == len(PHOTO_READERS)


def test_conform_fills_missing_keys_and_turns_numbers_into_text():
    fields = {
        "patient": {"name": "Raj", "age": 45},
        "medications": [{"name": "Metformin", "dose": 500, "frequency": "BD"}],
        "vitals": {"bp": "135/85", "pulse": 78, "other": []},
        "allergies": [],
    }
    coerced = _conform_to_template(fields, DEFAULT_TEMPLATE)
    assert coerced["patient"]["age"] == "45"
    assert coerced["medications"][0]["dose"] == "500"
    assert coerced["vitals"]["pulse"] == "78"
    assert coerced["medications"][0]["frequency"] == "BD"
    assert coerced["vitals"]["other"] == []
    assert _conform_to_template({"patient": {"name": "A"}, "extra": 1}, DEFAULT_TEMPLATE)["patient"]["age"] is None
    assert "extra" not in _conform_to_template({"extra": 1}, DEFAULT_TEMPLATE)
