"""Text recognition with PaddleOCR's Devanagari recognizer (PP-OCRv5).

Finds text lines and reads them on the conditioned page. Lines come back in
the order PaddleOCR returns them, which follows the page top to bottom.
"""

from __future__ import annotations

import os
import threading

import numpy as np

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

_RECOGNIZER = "devanagari_PP-OCRv5_mobile_rec"
_lock = threading.Lock()
_engine = None


def _load():
    global _engine
    if _engine is None:
        from paddleocr import PaddleOCR

        _engine = PaddleOCR(
            text_recognition_model_name=_RECOGNIZER,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    return _engine


def run_paddle_ocr(image: np.ndarray) -> dict:
    rgb = np.stack([image] * 3, axis=-1) if image.ndim == 2 else image
    with _lock:
        results = _load().predict(rgb)
    regions = [
        {"bbox": [[float(x), float(y)] for x, y in poly], "text": text, "confidence": float(score)}
        for page in results
        for poly, text, score in zip(page["rec_polys"], page["rec_texts"], page["rec_scores"])
    ]
    return {"text": "\n".join(r["text"] for r in regions), "export": None, "regions": regions}
