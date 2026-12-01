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
import re

import cv2
import numpy as np
from pipeline.ollama_client import DEFAULT_TIMEOUT, MODEL, OLLAMA_URL, chat

from pipeline.output_templates import template_schema, validation_error

# Failure modes seen on real pages: the doctor's name (printed on the
# letterhead, signature and stamp) returned as the patient's, "50 mcg"
# returned as "50 mg", and table rows dropped.
CLINICAL_READING_RULES = (
    "Rules for clinical records: "
    "The patient is the person the record is about, usually written after a label such as "
    "Name / Patient / रोगी का नाम. Never use the doctor's, clinic's, hospital's or pharmacy's "
    "name from the letterhead, signature or stamp as the patient. "
    "Copy every number and unit exactly as written: mcg is not mg, and 0.5 is not 5. "
    "Include every medication row that is written, in order, once each, and nothing that is not written. "
    "For each medication, frequency is how often it is taken (for example twice a day, 1-0-1, "
    "once a week, at night, as needed), never a quantity such as 1 tablet. "
    "Do not add explanations, definitions or meanings to any value."
)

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
appropriate. Do not include any explanation, only the JSON object.

""" + CLINICAL_READING_RULES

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
appropriate. Do not include any explanation, only the JSON object.

""" + CLINICAL_READING_RULES


ORIGINAL_SCRIPT_RULE = (
    "Copy every value exactly as it is written in the image, in its original script. "
    "If a word is written in Devanagari, output it in Devanagari. Do not translate or transliterate anything."
)

PLAIN_TRANSCRIPTION_PROMPT = (
    "Transcribe the supplied document faithfully as plain text. "
    "Keep the original script, language, numbers and line order. Transcribe each visible line once. "
    "Mark illegible content as [unreadable]; do not guess or add inferred context. "
    "Return only the transcription, without JSON or commentary."
)


_CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def parse_json_text(raw: str, schema: dict | None = None) -> dict:
    fenced = _CODE_FENCE.match(raw)
    try:
        fields = json.loads(fenced.group(1) if fenced else raw)
        if schema is not None and (error := validation_error(fields, schema)):
            return {"error": f"model output did not match the template: {error}", "raw": raw}
        return fields
    except json.JSONDecodeError:
        return {"error": "model did not return valid JSON", "raw": raw}


def _parse_json_response(response: dict, schema: dict | None = None) -> dict:
    return parse_json_text(response["message"]["content"], schema)


def _output_prompt(template: dict | None, from_image: bool) -> str:
    if template is None:
        return IMAGE_SCHEMA_PROMPT if from_image else SCHEMA_PROMPT
    source = "photographed handwritten clinical record" if from_image else "OCR text of a handwritten clinical record"
    return (
        f"Extract structured data from the {source}. Return a single JSON object "
        "with exactly the structure and keys of the template below. Template values "
        "are type examples, NEVER facts or defaults to copy. A list's example describes "
        "each item; return [] when no items are present. Use null for missing scalar "
        "values. Extract only explicit source information. Do not invent or infer values. "
        "No commentary.\n" + CLINICAL_READING_RULES + "\nTemplate:\n" + json.dumps(template, ensure_ascii=False)
    )


def extract_fields(ocr_text: str, timeout: float = DEFAULT_TIMEOUT, *, template: dict | None = None) -> dict:
    """Prompts local MedGemma (via Ollama) for schema-constrained JSON
    extraction from OCR text.

    Returns the parsed dict on success, or a dict with an "error" key
    (plus the raw model output) if the model didn't return valid JSON.
    """
    response = chat(
        {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": _output_prompt(template, False)},
                {"role": "user", "content": ocr_text},
            ],
            "format": template_schema(template) if template is not None else "json",
            "stream": False,
        },
        timeout=timeout,
    )
    return _parse_json_response(response, template_schema(template) if template is not None else None)


def extract_fields_from_image(image: np.ndarray, timeout: float = DEFAULT_TIMEOUT, *, template: dict | None = None) -> dict:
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

    response = chat(
        {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": _output_prompt(template, True)},
                {"role": "user", "content": "", "images": [b64_image]},
            ],
            "format": template_schema(template) if template is not None else "json",
            "stream": False,
        },
        timeout=timeout,
    )
    return _parse_json_response(response, template_schema(template) if template is not None else None)


def photo_output_prompt(template: dict | None) -> str:
    """Prompt for readers that keep the page's own script (no translation of the text)."""
    return f"{_output_prompt(template, True)}\n\n{ORIGINAL_SCRIPT_RULE}"


def read_plain_text(*, text: str | None = None, image: np.ndarray | None = None,
                    timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Read the source as plain text, without a JSON output constraint."""
    user = {"role": "user", "content": text or "Transcribe this page."}
    if image is not None:
        ok, buf = cv2.imencode(".png", image)
        if not ok:
            return {"error": "could not encode image for MedGemma"}
        user["images"] = [base64.b64encode(buf.tobytes()).decode("ascii")]
    response = chat(
        {"model": MODEL, "stream": False, "messages": [
            {"role": "system", "content": PLAIN_TRANSCRIPTION_PROMPT}, user,
        ]},
        timeout=timeout,
    )
    return {"text": response["message"]["content"], "structured": False}
