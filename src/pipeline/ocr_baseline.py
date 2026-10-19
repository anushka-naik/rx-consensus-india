"""S1 baseline -- plain pretrained docTR OCR.

Phase 1 only (spec Section 5): a single engine, no ensemble, no
arbitration. Purpose is proving the S0 -> S1 path works end to end on a
real photographed page before the full 7-engine bank is built out.
"""

import threading

import numpy as np
from doctr.models import ocr_predictor

_model = None
MODEL_LOCK = threading.RLock()


def _get_model():
    global _model
    if _model is None:
        _model = ocr_predictor(pretrained=True)
    return _model


def run_ocr(conditioned_gray: np.ndarray) -> dict:
    """Runs docTR on a conditioned (grayscale, not binarized) page image.

    Returns docTR's raw exported dict alongside a flattened plain-text
    string for quick inspection.
    """
    rgb = np.stack([conditioned_gray] * 3, axis=-1)
    with MODEL_LOCK:
        result = _get_model()([rgb])
    export = result.export()
    text = "\n".join(
        " ".join(word["value"] for word in line["words"])
        for page in export["pages"]
        for block in page["blocks"]
        for line in block["lines"]
    )
    return {"export": export, "text": text}
