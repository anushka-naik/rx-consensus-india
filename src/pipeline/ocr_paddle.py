"""Text recognition with PaddleOCR's Devanagari recognizer (PP-OCRv5).

Finds text lines and reads them on the conditioned page. Lines come back in
the order PaddleOCR returns them, which follows the page top to bottom.
"""

from __future__ import annotations

import json
import os
import selectors
import subprocess
import tempfile
import threading
from pathlib import Path

import cv2

import numpy as np

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

_RECOGNIZER = "devanagari_PP-OCRv5_mobile_rec"
_lock = threading.Lock()
_engine = None
ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".paddle-env" / "bin" / "python"
WORKER = ROOT / "scripts" / "paddle_worker.py"
_worker = None
_worker_log = None


def _read_with_worker(image: np.ndarray) -> dict:
    global _worker, _worker_log
    with _lock:
        if _worker is None or _worker.poll() is not None:
            if _worker_log is not None:
                _worker_log.close()
            _worker_log = tempfile.TemporaryFile(mode="w+t")
            _worker = subprocess.Popen(
                [str(PYTHON), str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=_worker_log, text=True, encoding="utf-8",
            )
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as file:
            image_path = Path(file.name)
        try:
            if not cv2.imwrite(str(image_path), image):
                raise RuntimeError("Could not encode the PaddleOCR input image.")
            _worker.stdin.write(json.dumps({"image": str(image_path)}) + "\n")
            _worker.stdin.flush()
            with selectors.DefaultSelector() as selector:
                selector.register(_worker.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=600):
                    _worker.kill()
                    _worker.wait()
                    raise RuntimeError("PaddleOCR exceeded its 10-minute startup/inference allowance.")
            raw = _worker.stdout.readline()
            if not raw:
                _worker_log.seek(0)
                raise RuntimeError("PaddleOCR worker stopped: " + _worker_log.read()[-2500:])
            reply = json.loads(raw)
            if "error" in reply:
                raise RuntimeError("PaddleOCR failed: " + reply["error"])
            return reply
        finally:
            image_path.unlink(missing_ok=True)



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
    if PYTHON.exists():
        return _read_with_worker(image)
    rgb = np.stack([image] * 3, axis=-1) if image.ndim == 2 else image
    with _lock:
        results = _load().predict(rgb)
    regions = [
        {"bbox": [[float(x), float(y)] for x, y in poly], "text": text, "confidence": float(score)}
        for page in results
        for poly, text, score in zip(page["rec_polys"], page["rec_texts"], page["rec_scores"])
    ]
    return {"text": "\n".join(r["text"] for r in regions), "export": None, "regions": regions}
