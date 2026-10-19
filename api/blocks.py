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

from pipeline.agreement import compare_extractions
from pipeline.conditioning import condition_image
from pipeline.extraction_medgemma import extract_fields, extract_fields_from_image
from pipeline.ocr_baseline import run_ocr
from pipeline.ocr_indic_easyocr import run_indic_ocr
from pipeline.translation_medgemma import translate_fields


@dataclass
class Block:
    id: str
    kind: str  # "condition" | "ocr" | "extract" | "translate" | "agree"
    label: str
    depends_on: tuple[str, ...]
    run: Callable[[dict], dict]
    slot: str | None = None
    to_public: Callable[[dict], dict] | None = None
    any_deps: bool = False  # see api/graph.py
    cacheable: bool = True  # see api/cache.py; False for cheap, still-changing logic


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
        output = {"text": result["text"], "export": result.get("export")}
        # Preserve Indic detection boxes for the UI evidence overlay. Convert
        # numpy scalar coordinates before exposing them over JSON/SSE.
        if "raw" in result:
            output["regions"] = [
                {"bbox": [[float(x), float(y)] for x, y in bbox],
                 "text": text, "confidence": float(confidence)}
                for bbox, text, confidence in result["raw"]
            ]
            output["dimensions"] = list(inputs["conditioned"].shape[:2])
        return output

    return _run


def _run_extract_text(inputs: dict) -> dict:
    text = inputs["text"]
    if not text:
        return {"fields": None, "skipped_reason": "no OCR text"}
    return {"fields": extract_fields(text)}


def _run_extract_image(inputs: dict) -> dict:
    return {"fields": extract_fields_from_image(inputs["conditioned"])}


# Each extractor gets its own translation block; agreement compares the
# translated fields but reports them under the extractor's id.
EXTRACTORS = (
    "extract_medgemma_text_doctr",
    "extract_medgemma_text_easyocr",
    "extract_medgemma_image",
)
TRANSLATOR_FOR = {extract_id: f"translate_{extract_id.removeprefix('extract_medgemma_')}" for extract_id in EXTRACTORS}
EXTRACTOR_FOR = {v: k for k, v in TRANSLATOR_FOR.items()}


def _run_translate(inputs: dict) -> dict:
    fields = inputs.get("fields")
    if not isinstance(fields, dict) or "error" in fields:
        # Nothing usable to translate; pass it on so agreement reports why.
        return {"fields": fields, "original_fields": fields, "translated": False}
    return {**translate_fields(fields), "original_fields": fields}


def _run_agreement(inputs: dict) -> dict:
    by_extractor = {EXTRACTOR_FOR[dep]: out for dep, out in inputs["by_dep"].items()}
    result = compare_extractions({src: out.get("fields") for src, out in by_extractor.items()})
    before = compare_extractions(
        {src: out.get("original_fields") for src, out in by_extractor.items()}
    )
    result["before_translation"] = before["summary"]
    result["translated"] = {src: bool(out.get("translated")) for src, out in by_extractor.items()}
    return result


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
        *[
            Block(
                id=TRANSLATOR_FOR[extract_id],
                kind="translate",
                label=f"Translate → English ({source})",
                depends_on=(extract_id,),
                run=_run_translate,
            )
            for extract_id, source in zip(EXTRACTORS, ("docTR", "EasyOCR", "image"))
        ],
        Block(
            id="agreement",
            kind="agree",
            label="Field agreement",
            depends_on=tuple(TRANSLATOR_FOR.values()),
            any_deps=True,
            cacheable=False,
            run=_run_agreement,
        ),
    ]
}


def configured_blocks(structured: bool, template: dict) -> dict[str, Block]:
    """Per-run callables keep concurrent output configurations isolated."""
    from dataclasses import replace

    from pipeline.agreement import compare_template_extractions
    from pipeline.extraction_medgemma import read_plain_text
    from pipeline.output_templates import DEFAULT_TEMPLATE

    configured = dict(BLOCKS)

    def extract_text(inputs):
        if not inputs.get("text"):
            return {"fields": None, "skipped_reason": "no OCR text"} if structured else {"text": "", "structured": False}
        if not structured:
            return read_plain_text(text=inputs["text"])
        return {"fields": extract_fields(inputs["text"], template=template)}

    def extract_image(inputs):
        if not structured:
            return read_plain_text(image=inputs["conditioned"])
        return {"fields": extract_fields_from_image(inputs["conditioned"], template=template)}

    def translate(inputs):
        fields = inputs.get("fields")
        if not isinstance(fields, dict) or "error" in fields:
            return {"fields": fields, "original_fields": fields, "translated": False}
        return {**translate_fields(fields, template=template), "original_fields": fields}

    def agree(inputs):
        by_extractor = {EXTRACTOR_FOR[dep]: out for dep, out in inputs["by_dep"].items()}
        compare = compare_extractions if template == DEFAULT_TEMPLATE else compare_template_extractions
        result = compare({src: out.get("fields") for src, out in by_extractor.items()})
        before = compare({src: out.get("original_fields") for src, out in by_extractor.items()})
        result["before_translation"] = before["summary"]
        result["translated"] = {src: bool(out.get("translated")) for src, out in by_extractor.items()}
        return result

    for block_id, block in BLOCKS.items():
        if block.kind == "extract":
            configured[block_id] = replace(block, run=extract_image if block_id.endswith("_image") else extract_text)
        elif block.kind == "translate":
            configured[block_id] = replace(block, run=translate)
        elif block.kind == "agree":
            configured[block_id] = replace(block, run=agree)
    return configured
