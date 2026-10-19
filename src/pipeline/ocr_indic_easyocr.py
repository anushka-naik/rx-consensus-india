"""Indic (Devanagari) HTR spike -- EasyOCR's pretrained Hindi model.

Vanilla docTR (ocr_baseline.py) only knows Latin-script characters and
fabricates plausible-looking garbage on Devanagari input (confirmed
2026-09-15 against a real handwritten sample). PLATTER / the doctr
`indic`/`ihtr` branch (spec Section 6, spike 1) would likely do better on
handwriting specifically, since they're trained for it, but that code is
undocumented research code with uncertain checkpoint hosting -- a real
time risk. EasyOCR ships a pretrained Hindi/Devanagari recognizer that's
just a pip install, no research-branch wrangling, and is already one of
the seven S1 bank engines in the spec.

This is a spike result, not the final S1 Indic leg: EasyOCR's Devanagari
model is printed-text-oriented, so accuracy on handwriting is real but
imperfect. Good enough to prove Indic recognition is feasible on CPU
without training; PLATTER/doctr-indic remains worth trying later for a
possible accuracy upgrade.
"""

import threading

import numpy as np

_reader = None
READER_LOCK = threading.RLock()


def _get_reader():
    global _reader
    if _reader is None:
        import easyocr

        _reader = easyocr.Reader(["hi"], gpu=False)
    return _reader


def run_indic_ocr(conditioned_gray: np.ndarray) -> dict:
    """Runs EasyOCR's Hindi (Devanagari) model on a conditioned page image.

    Returns EasyOCR's raw (bbox, text, confidence) triples alongside a
    flattened plain-text string for quick inspection.
    """
    with READER_LOCK:
        results = _get_reader().readtext(conditioned_gray, detail=1)
    text = "\n".join(entry[1] for entry in results)
    return {"raw": results, "text": text}
