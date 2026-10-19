"""Independent experimental line-reading API; no changes to the full-page DAG."""
import hashlib
import json

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from pipeline.segmentation import segment_and_read, transcript_metrics
from pipeline.extraction_medgemma import extract_fields
from pipeline.output_templates import DEFAULT_TEMPLATE, template_schema
from pipeline.ollama_client import inference_trace

router = APIRouter(prefix="/api/segmentation")


@router.post("/read")
async def read(image: UploadFile = File(...), region: str | None = Form(None), recognizer: str = Form("easyocr_hi")):
    if recognizer not in {"easyocr_hi", "doctr_latin"}:
        raise HTTPException(400, "Choose easyocr_hi or doctr_latin.")
    data = await image.read(20_000_001)
    if len(data) > 20_000_000:
        raise HTTPException(413, "Use an image smaller than 20 MB.")
    gray = await run_in_threadpool(cv2.imdecode, np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise HTTPException(400, "Could not decode the image.")
    height, width = gray.shape
    if height * width > 20_000_000 or min(height, width) < 8:
        raise HTTPException(400, "Use an image between 8 pixels per side and 20 megapixels.")
    box = None
    if region is not None:
        try:
            box = json.loads(region)
            if (not isinstance(box, list) or len(box) != 4
                or not all(type(v) is int for v in box)
                or not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height)):
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(400, "Region must be [left, top, right, bottom] within the original image.")
    try:
        result = await run_in_threadpool(segment_and_read, gray, box, recognizer)
        result["source_sha256"] = hashlib.sha256(data).hexdigest()
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class TranscriptLine(BaseModel):
    id: str = Field(max_length=40)
    text: str = Field(max_length=4000)
    reviewed: bool = False


class Extraction(BaseModel):
    lines: list[TranscriptLine] = Field(max_length=160)
    template: dict | None = None


def _extract(request: Extraction):
    # Only explicitly reviewed lines are admitted; original predictions remain
    # in the client's evidence export. The LLM does not repair handwriting.
    source = [{"id": line.id, "text": line.text} for line in request.lines if line.reviewed and line.text.strip()]
    if not source:
        raise HTTPException(400, "Review and include at least one readable line before extracting fields.")
    if len({line.id for line in request.lines}) != len(request.lines):
        raise HTTPException(400, "Line IDs must be unique.")
    template = request.template if request.template is not None else DEFAULT_TEMPLATE
    try:
        template_schema(template)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    with inference_trace() as trace:
        fields = extract_fields("\n".join(line["text"] for line in source), template=template)
    return {"fields": fields, "source_lines": source, "inference": trace,
            "note": "Fields are model predictions from reviewed text. Source lines identify the input, not verified per-field attribution."}


@router.post("/extract")
async def extract(request: Extraction):
    try:
        return await run_in_threadpool(_extract, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


class Evaluation(BaseModel):
    prediction: str = Field(max_length=8000)
    reference: str = Field(max_length=8000)


@router.post("/evaluate")
async def evaluate(request: Evaluation):
    try:
        return await run_in_threadpool(transcript_metrics, request.prediction, request.reference)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
