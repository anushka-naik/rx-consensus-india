"""Text recognition with Surya OCR, run in its own process.

Surya needs an older transformers than the rest of the pipeline, so its
worker (scripts/surya_worker.py) runs in .surya-env. This module keeps one
worker alive and sends it page images; the model loads once per worker.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np

from pipeline.ollama_client import _MODEL_SLOT
from pipeline.torch_lock import TORCH_LOCK

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".surya-env" / "bin" / "python"
WORKER = ROOT / "scripts" / "surya_worker.py"

_lock = threading.Lock()
_worker: subprocess.Popen | None = None


def _start() -> subprocess.Popen:
    if not PYTHON.exists():
        raise RuntimeError(
            "Surya environment missing. Create it with: python3 -m venv .surya-env && "
            ".surya-env/bin/pip install surya-ocr==0.6.13 transformers==4.44.2 "
            "tokenizers==0.19.1 huggingface_hub==0.24.6 ftfy"
        )
    return subprocess.Popen(
        [str(PYTHON), str(WORKER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )


def _worker_alive() -> bool:
    return _worker is not None and _worker.poll() is None


def run_surya_ocr(image: np.ndarray) -> dict:
    global _worker
    # Surya and the local models share the Apple GPU. Running them at the same
    # time corrupts Surya's output, so take the same locks they take.
    with _MODEL_SLOT, TORCH_LOCK, _lock:
        if not _worker_alive():
            _worker = _start()
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            cv2.imwrite(tmp.name, image)
            request = json.dumps({"image": tmp.name}) + "\n"
        try:
            _worker.stdin.write(request)
            _worker.stdin.flush()
            reply = json.loads(_worker.stdout.readline())
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    if "error" in reply:
        raise RuntimeError(f"Surya failed: {reply['error']}")
    return {"text": "\n".join(reply["lines"]), "export": None, "regions": reply["regions"]}
