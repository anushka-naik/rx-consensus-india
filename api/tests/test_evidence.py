"""Evidence metadata must remain in the conditioned image coordinate system."""
import json

import numpy as np

from api.blocks import _make_ocr_run


def test_indic_evidence_is_json_serializable_and_keeps_dimensions():
    image = np.zeros((120, 300), dtype=np.uint8)
    bbox = [[np.int64(10), np.int64(20)], [np.int64(90), np.int64(20)],
            [np.int64(90), np.int64(40)], [np.int64(10), np.int64(40)]]
    run = _make_ocr_run(lambda _: {"text": "नाम", "raw": [(bbox, "नाम", np.float32(.8))]})
    result = run({"conditioned": image})
    public = json.loads(json.dumps(result))
    assert public["dimensions"] == [120, 300]
    assert public["regions"][0]["bbox"] == [[10, 20], [90, 20], [90, 40], [10, 40]]
    assert public["regions"][0]["text"] == "नाम"
    assert 0 <= public["regions"][0]["confidence"] <= 1


def test_doctr_export_remains_available_for_word_evidence():
    export = {"pages": [{"blocks": []}]}
    run = _make_ocr_run(lambda _: {"text": "Test Patient", "export": export})
    result = run({"conditioned": np.zeros((10, 20), dtype=np.uint8)})
    assert result == {"text": "Test Patient", "export": export}
