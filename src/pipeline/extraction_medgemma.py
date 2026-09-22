"""S3 prototype -- schema-constrained extraction via a local MedGemma
model served through Ollama.

This is a Phase 1 / early-Phase-3 prototype: it takes the OCR text
(currently just plain docTR output, since S2 arbitration doesn't exist
yet) and prompts MedGemma for schema-constrained JSON. scispaCy/medspaCy
remain the classical-NER baselines the spec calls for in S3 -- this is
the LLM-based extractor they get compared against, not a replacement for
that comparison.

`extract_fields_from_image` is a separate spike: the `medgemma` pull in
use (4.3B) is multimodal, so it can take the conditioned page image
directly instead of going through OCR first. MedGemma's vision encoder
was trained on medical imaging (X-rays, derm photos, histopathology),
not photographed handwriting, so this is an open question rather than
an expected improvement -- kept alongside the OCR-text path for
side-by-side comparison, not as a replacement for it.

Requires an Ollama server running locally with the `medgemma` model
pulled (`ollama pull medgemma`).
"""

import base64
import json

import cv2
import numpy as np
import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "medgemma:latest"

SCHEMA_PROMPT = """You are extracting structured data from OCR'd text of a \
handwritten Indian clinical record. Extract only what is explicitly present \
in the text -- do not invent values. Respond with a single JSON object, no \
other prose, matching this schema exactly:

{
  "patient": {"name": string or null, "age": string or null},
  "conditions": [string, ...],
  "medications": [{"name": string, "dose": string or null, "frequency": string or null}, ...],
  "vitals": {"bp": string or null, "pulse": string or null, "other": [string, ...]},
  "allergies": [string, ...]
}

If a field has no information in the text, use null or an empty list as \
appropriate. Do not include any explanation, only the JSON object."""

IMAGE_SCHEMA_PROMPT = """You are extracting structured data directly from a \
photographed page of a handwritten Indian clinical record. Read the \
handwriting in the image yourself -- no OCR has been run. Extract only \
what is explicitly present in the image -- do not invent values. Respond \
with a single JSON object, no other prose, matching this schema exactly:

{
  "patient": {"name": string or null, "age": string or null},
  "conditions": [string, ...],
  "medications": [{"name": string, "dose": string or null, "frequency": string or null}, ...],
  "vitals": {"bp": string or null, "pulse": string or null, "other": [string, ...]},
  "allergies": [string, ...]
}

If a field has no information in the image, use null or an empty list as \
appropriate. Do not include any explanation, only the JSON object."""


def _parse_json_response(response: requests.Response) -> dict:
    response.raise_for_status()
    raw = response.json()["message"]["content"]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"error": "model did not return valid JSON", "raw": raw}


def extract_fields(ocr_text: str, timeout: float = 60.0) -> dict:
    """Prompts local MedGemma (via Ollama) for schema-constrained JSON
    extraction from OCR text.

    Returns the parsed dict on success, or a dict with an "error" key
    (plus the raw model output) if the model didn't return valid JSON.
    """
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": SCHEMA_PROMPT},
                {"role": "user", "content": ocr_text},
            ],
            "format": "json",
            "stream": False,
        },
        timeout=timeout,
    )
    return _parse_json_response(response)


def extract_fields_from_image(image: np.ndarray, timeout: float = 120.0) -> dict:
    """Prompts local MedGemma (via Ollama) for schema-constrained JSON
    extraction directly from a page image, bypassing OCR entirely.

    `image` is a grayscale array as returned by `condition_image`.
    Returns the parsed dict on success, or a dict with an "error" key
    (plus the raw model output) if the model didn't return valid JSON.
    """
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        return {"error": "could not encode image for MedGemma"}
    b64_image = base64.b64encode(buf.tobytes()).decode("ascii")

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": IMAGE_SCHEMA_PROMPT},
                {"role": "user", "content": "", "images": [b64_image]},
            ],
            "format": "json",
            "stream": False,
        },
        timeout=timeout,
    )
    return _parse_json_response(response)
