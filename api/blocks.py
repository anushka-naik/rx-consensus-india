"""Block registry: the pipeline demo's fixed DAG, expressed as a dict of
Block objects. Each block wraps one function from src/pipeline/*.

Metadata (id, kind, label, depends_on, slot, short_label) is served as-is by
GET /api/blocks for the frontend to render the graph shape. `run` is
the actual pipeline call, invoked by the executor (api/graph.py) during
a POST /api/pipeline/run. `to_public` converts a block's raw result
(which may include a non-JSON-serializable numpy array) into a
JSON-safe dict for SSE events; blocks that already return JSON-safe
dicts leave it as None (the executor falls back to the raw result).

Photo readers (src/pipeline/photo_readers.py) generate their extraction and
translation blocks, so adding a model does not require editing the block list.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, replace
from typing import Callable

import cv2

from pipeline.agreement import compare_extractions, compare_template_extractions
from pipeline.conditioning import condition_image
from pipeline.conflict_diagnosis import diagnose, summarize
from pipeline.extraction_medgemma import extract_fields, read_plain_text
from pipeline.drug_lexicon import apply_lexicon
from pipeline.ocr_baseline import run_ocr
from pipeline.ocr_indic_easyocr import run_indic_ocr
from pipeline.ocr_paddle import run_paddle_ocr
from pipeline.ocr_surya import run_surya_ocr
from pipeline.output_templates import DEFAULT_TEMPLATE
from pipeline.photo_readers import PHOTO_READERS, PhotoReader
from pipeline.translation_medgemma import translate_fields
from pipeline.translation_sarvam import translate_fields_sarvam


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
    short_label: str | None = None  # column header in the agreement table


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
        elif "regions" in result:
            output["regions"] = result["regions"]
            output["dimensions"] = list(inputs["conditioned"].shape[:2])
        return output

    return _run


def _run_extract_text(inputs: dict) -> dict:
    text = inputs["text"]
    if not text:
        return {"fields": None, "skipped_reason": "no OCR text"}
    return {"fields": extract_fields(text)}


def _make_photo_run(reader: PhotoReader) -> Callable[[dict], dict]:
    def _run(inputs: dict) -> dict:
        return {"fields": reader.read(inputs["conditioned"])}

    return _run


def _make_translate_run(translator: str, template: dict | None = None) -> Callable[[dict], dict]:
    def _run(inputs: dict) -> dict:
        fields = inputs.get("fields")
        if not isinstance(fields, dict) or "error" in fields:
            # Nothing usable to translate; pass it on so agreement reports why.
            return {"fields": fields, "original_fields": fields, "translated": False}
        matched, lexicon = apply_lexicon(fields)
        if translator == "sarvam":
            translated = translate_fields_sarvam(matched)
        else:
            translated = translate_fields(matched, template=template)
        return {**translated, "original_fields": fields, "lexicon": lexicon}

    return _run


@dataclass(frozen=True)
class ExtractionSource:
    extract_id: str
    translate_id: str
    short_label: str
    translator: str
    label: str
    depends_on: str


TEXT_SOURCES = (
    ExtractionSource(
        "extract_medgemma_text_doctr", "translate_text_doctr", "Latin OCR", "medgemma",
        "MedGemma from docTR text", "ocr_doctr",
    ),
    ExtractionSource(
        "extract_medgemma_text_easyocr", "translate_text_easyocr", "Devanagari OCR", "medgemma",
        "MedGemma from EasyOCR Hindi text", "ocr_easyocr_hindi",
    ),
    ExtractionSource(
        "extract_medgemma_text_paddle", "translate_text_paddle", "PaddleOCR", "medgemma",
        "MedGemma from PaddleOCR Devanagari text", "ocr_paddle_devanagari",
    ),
    ExtractionSource(
        "extract_medgemma_text_surya", "translate_text_surya", "Surya", "medgemma",
        "MedGemma from Surya Devanagari text", "ocr_surya_devanagari",
    ),
)
PHOTO_SOURCES = tuple(
    ExtractionSource(
        f"extract_{r.key}_image", f"translate_{r.key}_image", r.label, r.translator,
        f"{r.label} direct from image", "condition",
    )
    for r in PHOTO_READERS
)
SOURCES = TEXT_SOURCES + PHOTO_SOURCES

TRANSLATOR_FOR = {s.extract_id: s.translate_id for s in SOURCES}
EXTRACTOR_FOR = {v: k for k, v in TRANSLATOR_FOR.items()}
TRANSLATOR_NAME = {s.translate_id: s.translator for s in SOURCES}
PHOTO_READER_FOR = {f"extract_{r.key}_image": r for r in PHOTO_READERS}


from pipeline.safety_checks import check_readers, check_record  # noqa: E402


def _agreement(inputs: dict, compare: Callable[[dict], dict]) -> dict:
    by_extractor = {EXTRACTOR_FOR[dep]: out for dep, out in inputs["by_dep"].items()}
    result = compare({src: out.get("fields") for src, out in by_extractor.items()})
    before = compare({src: out.get("original_fields") for src, out in by_extractor.items()})
    result["before_translation"] = before["summary"]
    result["translated"] = {src: bool(out.get("translated")) for src, out in by_extractor.items()}
    before_rows = {row["field"]: row for row in before["rows"]}
    for row in result["rows"]:
        row["diagnosis"] = diagnose(row, before_rows.get(row["field"]))
    result["diagnosis_summary"] = summarize(result["rows"])
    # Flags only; no value is changed (src/pipeline/safety_checks.py).
    result["safety"] = check_record(result["rows"])
    result["safety_by_reader"] = check_readers(result["rows"])
    return result


def _build_blocks() -> dict[str, Block]:
    text_extract = [
        Block(
            id=s.extract_id,
            kind="extract",
            label=s.label,
            depends_on=(s.depends_on,),
            run=_run_extract_text,
            short_label=s.short_label,
        )
        for s in TEXT_SOURCES
    ]
    photo_extract = [
        Block(
            id=s.extract_id,
            kind="extract",
            label=s.label,
            depends_on=(s.depends_on,),
            run=_make_photo_run(PHOTO_READER_FOR[s.extract_id]),
            short_label=s.short_label,
        )
        for s in PHOTO_SOURCES
    ]
    translate = [
        Block(
            id=s.translate_id,
            kind="translate",
            label=f"Translate → English ({s.short_label})",
            depends_on=(s.extract_id,),
            run=_make_translate_run(s.translator),
        )
        for s in SOURCES
    ]
    return {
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
                id="ocr_paddle_devanagari",
                kind="ocr",
                label="PaddleOCR Devanagari",
                depends_on=("condition",),
                slot="ocr",
                run=_make_ocr_run(run_paddle_ocr),
            ),
            Block(
                id="ocr_surya_devanagari",
                kind="ocr",
                label="Surya OCR (Hindi + English)",
                depends_on=("condition",),
                slot="ocr",
                run=_make_ocr_run(run_surya_ocr),
            ),
            *text_extract,
            *photo_extract,
            *translate,
            Block(
                id="agreement",
                kind="agree",
                label="Field agreement",
                depends_on=tuple(TRANSLATOR_FOR.values()),
                any_deps=True,
                cacheable=False,
                run=lambda inputs: _agreement(inputs, compare_extractions),
            ),
        ]
    }


BLOCKS: dict[str, Block] = _build_blocks()


def configured_blocks(structured: bool, template: dict) -> dict[str, Block]:
    """Per-run callables keep concurrent output configurations isolated."""
    configured = dict(BLOCKS)
    compare = compare_extractions if template == DEFAULT_TEMPLATE else compare_template_extractions

    def extract_text(inputs):
        if not inputs.get("text"):
            return {"fields": None, "skipped_reason": "no OCR text"} if structured else {"text": "", "structured": False}
        if not structured:
            return read_plain_text(text=inputs["text"])
        return {"fields": extract_fields(inputs["text"], template=template)}

    def photo_extract(reader: PhotoReader):
        def run(inputs):
            if not structured:
                return reader.transcribe(inputs["conditioned"])
            return {"fields": reader.read(inputs["conditioned"], template=template)}

        return run

    for block_id, block in BLOCKS.items():
        if block.kind == "extract":
            run = photo_extract(PHOTO_READER_FOR[block_id]) if block_id in PHOTO_READER_FOR else extract_text
            configured[block_id] = replace(block, run=run)
        elif block.kind == "translate":
            configured[block_id] = replace(
                block, run=_make_translate_run(TRANSLATOR_NAME[block_id], template)
            )
        elif block.kind == "agree":
            configured[block_id] = replace(block, run=lambda inputs: _agreement(inputs, compare))
    return configured
