"""Block registry: the pipeline demo's fixed DAG, expressed as a dict of
Block objects. Each block wraps one function from src/pipeline/*.

Metadata (id, kind, label, depends_on, slot) is served as-is by
GET /api/blocks for the frontend to render the graph shape. `run` is
the actual pipeline call, invoked by the executor (api/graph.py) during
a POST /api/pipeline/run. `to_public` converts a block's raw result
(which may include a non-JSON-serializable numpy array) into a
JSON-safe dict for SSE events; blocks that already return JSON-safe
dicts leave it as None (the executor falls back to the raw result).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Callable

import cv2

from pipeline.conditioning import condition_image
from pipeline.extraction_medgemma import extract_fields, extract_fields_from_image
from pipeline.ocr_baseline import run_ocr
from pipeline.ocr_indic_easyocr import run_indic_ocr


@dataclass
class Block:
    id: str
    kind: str  # "condition" | "ocr" | "extract"
    label: str
    depends_on: tuple[str, ...]
    run: Callable[[dict], dict]
    slot: str | None = None
    to_public: Callable[[dict], dict] | None = None


def _run_condition(inputs: dict) -> dict:
    return {"conditioned": condition_image(inputs["image_path"])}


def _condition_to_public(result: dict) -> dict:
    ok, buf = cv2.imencode(".png", result["conditioned"])
    if not ok:
        return {"conditioned_image_png_base64": None}
    return {"conditioned_image_png_base64": base64.b64encode(buf.tobytes()).decode("ascii")}


def _make_ocr_run(engine: Callable) -> Callable[[dict], dict]:
    def _run(inputs: dict) -> dict:
        result = engine(inputs["conditioned"])
        return {"text": result["text"], "export": result.get("export")}

    return _run


def _run_extract_text(inputs: dict) -> dict:
    text = inputs["text"]
    if not text:
        return {"fields": None, "skipped_reason": "no OCR text"}
    return {"fields": extract_fields(text)}


def _run_extract_image(inputs: dict) -> dict:
    return {"fields": extract_fields_from_image(inputs["conditioned"])}


BLOCKS: dict[str, Block] = {
    b.id: b
    for b in [
        Block(
            id="condition",
            kind="condition",
            label="Condition image",
            depends_on=(),
            run=_run_condition,
            to_public=_condition_to_public,
        ),
        Block(
            id="ocr_doctr",
            kind="ocr",
            label="docTR (Latin)",
            depends_on=("condition",),
            slot="ocr",
            run=_make_ocr_run(run_ocr),
        ),
        Block(
            id="ocr_easyocr_hindi",
            kind="ocr",
            label="EasyOCR Hindi (Devanagari)",
            depends_on=("condition",),
            slot="ocr",
            run=_make_ocr_run(run_indic_ocr),
        ),
        Block(
            id="extract_medgemma_text_doctr",
            kind="extract",
            label="MedGemma from docTR text",
            depends_on=("ocr_doctr",),
            run=_run_extract_text,
        ),
        Block(
            id="extract_medgemma_text_easyocr",
            kind="extract",
            label="MedGemma from EasyOCR Hindi text",
            depends_on=("ocr_easyocr_hindi",),
            run=_run_extract_text,
        ),
        Block(
            id="extract_medgemma_image",
            kind="extract",
            label="MedGemma direct from image",
            depends_on=("condition",),
            run=_run_extract_image,
        ),
    ]
}
