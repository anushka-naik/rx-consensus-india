import numpy as np

from api.blocks import _make_ocr_run


def test_ocr_block_passes_line_boxes_through():
    def engine(image):
        return {"text": "सीमा", "export": None,
                "regions": [{"bbox": [[1.0, 2.0], [3.0, 2.0], [3.0, 4.0]], "text": "सीमा", "confidence": 0.9}]}

    out = _make_ocr_run(engine)({"conditioned": np.zeros((10, 20), dtype=np.uint8)})
    assert out["regions"][0]["text"] == "सीमा"
    assert out["dimensions"] == [10, 20]
